// 승인 대기 (A-02 승인 카드), api-spec 3장. 결정 버튼은 맨 아래(보낼 답변 아래)
import { Fragment, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, type Decision } from '../api';
import { APKIND, Badge, CHANNEL, fmt, highlightPromises, PAYER, REASON, waitText, won } from '../lib/format';
import { useLoad, usePageContext, useStore } from '../store';
import type { Approval } from '../types';
import RiskMatches from '../components/RiskMatches';
import { riskLabel, riskTitle } from '../labels';
// @ts-ignore 목 데이터는 JS
import { tplReturnConfirmed } from '../api/mock/db.js';

const JUDGE: Record<string, string> = { defective: '불량', damaged: '파손', wrong_item: '오배송', change_of_mind: '단순 변심' };
const FILTERS: [string, string][] = [['pending', '대기'], ['approved,rejected,stale,failed', '결정됨'], ['', '전체']];
const BLANK = /\[[^\]]{1,30}\]/g; // draft_blanks 와 같은 규칙(api-spec 0-4)
const blanksOf = (s: string) => Array.from(new Set(s.match(BLANK) || []));
// 입력한 값만 채운다. 입력값에 적은 대괄호는 지운다.
const fill = (s: string, v: Record<string, string>) => s.replace(BLANK, (b) => (v[b] || '').replace(/[[\]]/g, '').trim() || b);
const maker = (a: { created_by: string; origin?: string }) => (a.origin === 'assistant' ? 'A-04 셀러 비서' : a.created_by === 'agent' ? 'A-01' : a.created_by === 'monitor' ? 'A-03 감시' : '시스템(검수 입력)');

export default function Approvals() {
  const [sp, setSp] = useSearchParams();
  const [filter, setFilter] = useState('pending');
  const selId = Number(sp.get('id')) || null;
  const { data: all } = useLoad(() => api.listApprovals(''), []);
  const pick = (f: string) => (all?.items || []).filter((a) => !f || f.split(',').includes(a.status));
  const items = pick(filter).sort((a, b) => b.waiting_minutes - a.waiting_minutes);
  useEffect(() => { if (!selId && items.length) setSp({ id: String(items[0].id) }, { replace: true }); }, [selId, items.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div className="page-head"><div><h1>승인 대기</h1><span className="muted">되돌리기 어려운 처리(금액·환불·일정 약속)는 에이전트가 초안만 만들고, 대표가 여기서 승인해야 실행됩니다.</span></div></div>
      <div className="split" style={{ ['--list-w' as any]: '350px' }}>
        <div className="card tight">
          <div className="tabs" style={{ padding: '0 8px', margin: 0 }}>{FILTERS.map(([f, l]) => <button key={f} className={f === filter ? 'on' : ''} onClick={() => setFilter(f)}>{l} {pick(f).length}</button>)}</div>
          <table><tbody>
            {items.map((a) => (
              <tr key={a.id} className={'click ' + (a.id === selId ? 'sel' : '')} onClick={() => setSp({ id: String(a.id) })}><td>
                <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', rowGap: 4 }}><span><span className="badge b-dark">{a.kind}</span> <Badge map="approval" v={a.status} /></span>
                  <small className={a.status === 'pending' && a.waiting_minutes >= 240 ? 'badge b-red' : 'muted'}>{a.status === 'pending' ? '대기 ' + waitText(a.waiting_minutes) : ''}</small></div>
                <div style={{ marginTop: 4 }}><b>{a.title}</b>{a.origin === 'assistant' && <> <span className="badge b-purple">{a.requested_by?.role === 'staff' ? '직원 요청' : '비서 요청'}</span></>}</div>
                <div className="muted"><small>APV-{a.id} · {a.customer.name}{a.order_no ? ' · ' + a.order_no : ''} · 만든 쪽 {maker(a)}</small></div>
              </td></tr>
            ))}
            {!items.length && <tr><td className="muted">{all ? '카드가 없습니다.' : '불러오는 중…'}</td></tr>}
          </tbody></table>
        </div>
        <div>{selId ? <Detail id={selId} /> : <div className="card muted">카드를 고르세요. AP-03 카드는 <Link to="/returns">반품·검수</Link>에서 검수 결과를 입력하면 생깁니다.</div>}</div>
      </div>
    </>
  );
}

function Detail({ id }: { id: number }) {
  const { data: a, error } = useLoad(() => api.getApproval(id), [id]);
  usePageContext(a ? { page: 'approval_detail', approval_id: a.id, order_no: a.order_no, label: 'APV-' + a.id + ' ' + a.kind + (a.order_no ? ' · 주문 ' + a.order_no : '') } : null);
  if (error) return <div className="alert crit">{error.message}</div>;
  if (!a || a.id !== id) return <div className="card muted">불러오는 중…</div>;
  return <Card key={a.id + a.status} a={a} />;
}

function Card({ a }: { a: Approval }) {
  const { user, bump, toast } = useStore();
  const pending = a.status === 'pending';
  const canDecide = pending && user?.role === 'owner';
  const ed = a.edits || {};
  const [fee, setFee] = useState<string>(ed.fee_payer || a.action?.fee_payer);
  const [judge, setJudge] = useState<string>(ed.judgement || a.action?.judgement);
  const [amt, setAmt] = useState<number>(ed.refund_amount ?? a.action?.refund_amount);
  const [amtReason, setAmtReason] = useState<string>(ed.edit_reason || '');
  const [base, setReply] = useState<string>(ed.reply_body || a.draft_reply || ''); // 빈칸을 채우기 전 문장
  const [vals, setVals] = useState<Record<string, string>>({});
  const reply = fill(base, vals);
  const [touched, setTouched] = useState<boolean>(!!ed.reply_body);
  const [rejOpen, setRejOpen] = useState(false);
  const [rr, setRr] = useState<string>(a.reject_reasons?.[0]?.code || 'manual');
  const [note, setNote] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const { data: customers } = useLoad(() => api.listCustomers(), []);
  const cu = customers?.items.find((c) => c.id === a.customer?.id) || { name: a.customer?.name } as any;

  // 템플릿 답변은 사람이 손대기 전까지 값에 맞춰 다시 만든다(실제 확정 문장은 backend 가 재렌더링)
  function regen(nextFee: string) { if (!touched && a.kind === 'AP-01') setReply(tplReturnConfirmed(a.customer?.name?.replace('*', '') || '', nextFee, a.return?.pickup_date || '2026-12-10')); }
  function changeAmt(v: number) {
    setAmt(v);
    if (!touched) setReply(v === a.action.refund_amount ? a.draft_reply : a.draft_reply.replace(/환불 금액 [\d,]+원 \([^)]*\)/, '환불 금액 ' + won(v)));
  }
  const edits = useMemo(() => {
    const e: Record<string, any> = {};
    if (a.kind === 'AP-01') { if (fee !== a.action.fee_payer) e.fee_payer = fee; if (judge !== a.action.judgement) e.judgement = judge; }
    if (a.kind === 'AP-03' && amt !== a.action.refund_amount) { e.refund_amount = amt; e.edit_reason = amtReason.trim(); }
    if (reply !== a.draft_reply && (touched || a.kind === 'AP-06' || blanksOf(a.draft_reply || '').length)) e.reply_body = reply;
    return e;
  }, [a, fee, judge, amt, amtReason, reply, touched]);
  const changed = Object.keys(edits).filter((k) => k !== 'edit_reason');
  const left = blanksOf(reply);
  const hasBlank = left.length > 0;
  const blankReason = hasBlank ? '[ ] 칸을 채워 주세요: ' + left.join(', ') : '';

  async function decide(req: Decision, msg: (r: any) => string) {
    setBusy(true); setErr('');
    try { const r = await api.decide(a.id, req); toast(msg(r)); bump(); }
    catch (e: any) { setErr(e.code + ': ' + e.message); }
    finally { setBusy(false); }
  }
  const approve = () => decide({ decision: 'approve', note: '', ...(changed.length ? { edits } : {}) },
    (r) => `승인 완료 — ${r.execution_result?.steps?.length ?? 0}개 동작 실행, 문의 상태 ${r.inquiry ? r.inquiry.status : '-'}`);
  const reject = () => decide({ decision: 'reject', reject_reason: rr, note, reply_body: null }, () => '반려 처리됨');

  const iq = a.inquiry;
  const inqId = iq?.id ?? a.inquiry_id; // 상세(Approval)는 inquiry 객체, 목록(ApprovalSummary)은 inquiry_id (api-spec 0-4)
  const ex = a.execution_result || { steps: [] };
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div><span className="badge b-dark">{a.kind} {APKIND[a.kind]}</span> <Badge map="approval" v={a.status} /> <small className="muted">APV-{a.id}</small><h2 style={{ margin: '6px 0 0' }}>{a.title}</h2></div>
        <div style={{ textAlign: 'right' }}><small className="muted">생성 {fmt(a.created_at)} · {maker(a)}</small><br />
          {pending ? <span className={'badge ' + (a.waiting_minutes >= 240 ? 'b-red' : 'b-amber')}>대기 {waitText(a.waiting_minutes)}</span> : <small>결정 {fmt(a.decided_at)} · {typeof a.decided_by === 'object' ? a.decided_by?.name : a.decided_by}</small>}</div>
      </div>
      {a.warnings?.length > 0 && <div className="alert crit" style={{ marginTop: 10 }}>경고: {a.warnings.map((w: string, i: number) => <span key={i} title={riskTitle(w)}>{i ? ', ' : ''}{riskLabel(w)}</span>)}</div>}
      <RiskMatches items={a.evidence?.risk_matches ?? iq?.risk_matches} />

      {a.origin === 'assistant' && (
        <div className="sec"><h3>셀러 비서 요청 <span className="badge b-purple">{a.requested_by?.role === 'staff' ? '직원 요청' : '비서 요청'}</span> <small className="muted">— origin: assistant</small></h3>
          <dl className="kv"><dt>요청한 사람</dt><dd>{a.requested_by ? `${a.requested_by.name} (${a.requested_by.role === 'owner' ? '대표' : '직원'})` : '-'}</dd>
            <dt>요청 문장 원문</dt><dd><div className="quote">{a.request_text}</div></dd></dl>
          {!iq && <small className="muted">연결된 고객 문의 없음 — 고객이 묻기 전에 보내는 선제 안내입니다.</small>}
        </div>
      )}
      {iq && (
        <div className="sec"><h3>고객 문의 원문 <small className="muted">— 고객이 쓴 그대로 (에이전트 해석 아님)</small></h3>
          <div className="quote">{iq.body}</div>
          <small className="muted">{CHANNEL[iq.channel]} · 접수 {fmt(iq.received_at)} · <Link to={'/inquiries?id=' + iq.id}>문의 #{iq.id} 처리 내역 보기</Link></small>
          {iq.has_attachment && <div className="row" style={{ marginTop: 8 }}><div className="photo">첨부 사진<br />{iq.attachment_note}<br />(예시 이미지)</div></div>}
        </div>
      )}

      <div className="sec"><h3>에이전트 판단 근거</h3><div className="agent-note">{a.summary}</div>
        {a.kind === 'AP-01' && a.evidence && <dl className="kv" style={{ marginTop: 8 }}>
          <dt>사유 분류</dt><dd><b>{REASON[a.evidence.reason ?? a.action?.reason] || '-'}</b></dd>
          <dt>수령 후 경과</dt><dd><b>{a.evidence.days_since_delivery}일</b> · 7일 이내 {a.evidence.within_7_days ? <span className="badge b-green">O</span> : <span className="badge b-red">X</span>} <small className="muted">(check_return_eligibility 결과)</small></dd>
          <dt>기본 부담 제안</dt><dd><b>{PAYER[a.evidence.default_fee_payer]}</b> (반품 배송비 6,000원)</dd></dl>}
        {a.kind === 'AP-03' && a.action?.breakdown && <>
          <table className="bd" style={{ marginTop: 8, maxWidth: 460 }}><tbody>
            {a.action.breakdown.lines.map((l: any, i: number) => <tr key={i}><td>{l.label}</td><td className="num">{won(l.amount)}</td></tr>)}
            <tr className="total"><td>환불 금액</td><td className="num">{won(a.action.breakdown.refund_amount)}</td></tr></tbody></table>
          {(a.action.breakdown.notes || []).map((n: string, i: number) => <div key={i} className="hint">근거: {n}</div>)}
        </>}
        {a.kind === 'AP-06' && a.evidence?.kv && <dl className="kv" style={{ marginTop: 8 }}>{a.evidence.kv.map((x: [string, string], i: number) => <Fragment key={i}><dt>{x[0]}</dt><dd>{x[1]}</dd></Fragment>)}</dl>}
        {a.kind === 'AP-06' && a.evidence && !a.evidence.kv && a.evidence.product && <dl className="kv" style={{ marginTop: 8 }}>
          <dt>상품·옵션</dt><dd>{a.evidence.product} / {a.evidence.option} (재고 {a.evidence.stock})</dd>
          <dt>내부 메모</dt><dd>{a.evidence.restock_note} <small className="muted">— 고객에게 그대로 약속하지 않음</small></dd></dl>}
      </div>

      <div className="sec"><h3>고객</h3><dl className="kv">
        <dt>이름</dt><dd><b>{cu.name}</b>{cu.customer_code && <small className="muted"> {cu.customer_code}</small>}</dd>
        <dt>연락처</dt><dd>{cu.phone || '-'} <small className="muted">(마스킹)</small></dd>
        <dt>문의 채널</dt><dd>{[cu.talktalk_id ? '채팅' : null, cu.store_account_id ? 'Q&A·스토어 계정' : null].filter(Boolean).join(' · ') || '-'}</dd>
        <dt>주문 이력</dt><dd>{cu.order_count !== undefined ? cu.order_count + '건' : '-'}</dd>
        <dt>연결 문의</dt><dd>{inqId ? <Link to={'/inquiries?id=' + inqId}>문의 #{inqId}</Link> : <span className="muted">없음 (선제 안내)</span>}</dd>
      </dl></div>
      <div className="sec"><h3>주문</h3>
        {a.order ? <dl className="kv">
          <dt>주문</dt><dd><Link to={'/orders/' + a.order.order_no}>{a.order.order_no}</Link> <Badge map="order" v={a.order.status} /></dd>
          <dt>상품</dt><dd>{a.order.items.map((i: any, k: number) => <div key={k}>{i.product_name} ({i.option_name}) ×{i.quantity} {won(i.line_total)}</div>)}</dd>
          <dt>결제 금액</dt><dd>{won(a.order.total_amount)}</dd>
          <dt>결제/발송/수령</dt><dd>{fmt(a.order.paid_at)} / {fmt(a.order.shipped_at)} / {fmt(a.order.delivered_at)}</dd>
          {a.return && <><dt>반품 건</dt><dd>{a.return.return_no} <Badge map="ret" v={a.return.status} /></dd></>}
        </dl> : <><span className="muted">연결 주문 없음 — 상품·견적 문의</span> · <Link to="/products">상품 상세(옵션별 재고)</Link></>}
      </div>

      <div className="sec"><h3>대표가 정할 값</h3>
        {a.kind === 'AP-01' && <>
          <div className="row"><span style={{ width: 110 }} className="muted">배송비 부담</span>
            {['seller', 'customer'].map((v) => <label key={v}><input type="radio" name="fee" disabled={!pending} checked={fee === v} onChange={() => { setFee(v); regen(v); }} /> {v === 'seller' ? '판매자 (불량 인정)' : '고객 (변심)'}</label>)}</div>
          <div className="row" style={{ marginTop: 6 }}><span style={{ width: 110 }} className="muted">판정</span>
            <select style={{ width: 200 }} value={judge} disabled={!pending} onChange={(e) => setJudge(e.target.value)}>{Object.keys(JUDGE).map((k) => <option key={k} value={k}>{JUDGE[k]}</option>)}</select>
            {canDecide && <><button className="btn sm" onClick={() => { setFee('customer'); setJudge('change_of_mind'); regen('customer'); }}>변심으로 처리</button><small className="muted">= 수정 후 승인(고객 부담·변심)</small></>}</div>
        </>}
        {a.kind === 'AP-03' && <>
          <div className="row"><span style={{ width: 110 }} className="muted">환불 금액</span><input type="number" style={{ width: 160 }} value={amt} min={0} max={a.order?.total_amount} disabled={!pending} onChange={(e) => changeAmt(Number(e.target.value))} /> 원 <small className="muted">0 이상, 결제액 {won(a.order?.total_amount)} 이하</small></div>
          <div className="row" style={{ marginTop: 6 }}><span style={{ width: 110 }} className="muted">변경 사유</span><input type="text" style={{ flex: 1 }} placeholder="금액을 바꾸면 필수" value={amtReason} disabled={!pending} onChange={(e) => setAmtReason(e.target.value)} /></div>
        </>}
        {a.kind === 'AP-06' && (hasBlank
          ? <p className="hint" style={{ margin: 0 }}>아래 입력칸을 채우면 답변 문장에 자동으로 들어갑니다.</p>
          : <p className="hint" style={{ margin: 0 }}>강조된 약속 항목(날짜·금액)을 확인하고, 필요하면 문구를 고친 뒤 승인하세요.</p>)}
        {!['AP-01', 'AP-03', 'AP-06'].includes(a.kind) && <p className="hint" style={{ margin: 0 }}>답변 문구만 고칠 수 있습니다.</p>}
      </div>

      <div className="sec"><h3>승인하면 실행되는 일 <small className="muted">(A-02 실행기, 한 번만 실행)</small></h3><ol className="steps">{(a.planned_steps || []).map((s: string, i: number) => <li key={i}>{s}</li>)}</ol></div>

      <div className="sec"><h3>승인 후 고객에게 보낼 답변 <small className="muted">(수정 가능)</small></h3>
        <div className="quote" style={{ marginBottom: 6 }}>{highlightPromises(reply)}</div>
        {pending && blanksOf(base).map((b) => (
          <div className="row" key={b} style={{ marginBottom: 6 }}><label htmlFor={'blank' + b} style={{ width: 130 }} className="muted">{b.slice(1, -1)}</label>
            <input id={'blank' + b} type="text" style={{ flex: 1 }} placeholder="대괄호 없이 입력" value={vals[b] || ''} onChange={(e) => setVals({ ...vals, [b]: e.target.value })} /></div>
        ))}
        <textarea value={reply} disabled={!pending} onChange={(e) => { setReply(e.target.value); setVals({}); setTouched(true); }} />
      </div>

      {pending ? (
        <div className="actions">
          {!canDecide && <div className="alert warn">파트타임(staff) 계정은 승인·반려할 수 없습니다. 대표(owner)로 로그인하세요. (API 403)</div>}
          {err && <div className="alert crit">{err}</div>}
          <div className="row">
            <button className="btn success" disabled={!canDecide || busy || hasBlank || (a.kind === 'AP-03' && 'refund_amount' in edits && !amtReason.trim())} onClick={approve}>{changed.length ? '수정 후 승인' : '승인'}</button>
            <button className="btn danger" disabled={!canDecide || busy} onClick={() => setRejOpen(true)}>반려</button>
            <span className="hint">{blankReason || (changed.length ? '바뀐 값: ' + changed.join(', ') : '')}{a.kind === 'AP-03' && 'refund_amount' in edits && !amtReason.trim() ? ' · 금액 변경 사유를 쓰세요' : ''}</span>
          </div>
          {rejOpen && <div className="reject-box" style={{ display: 'block' }}><b>반려 사유</b>
            <div className="row" style={{ margin: '6px 0' }}>{(a.reject_reasons || []).map((r: any) => <label key={r.code}><input type="radio" name="rr" checked={rr === r.code} onChange={() => setRr(r.code)} /> {r.label}</label>)}</div>
            <input type="text" placeholder="메모 (선택)" value={note} onChange={(e) => setNote(e.target.value)} />
            <div className="row" style={{ marginTop: 6 }}><button className="btn danger" disabled={busy} onClick={reject}>반려 확정</button><button className="btn" onClick={() => setRejOpen(false)}>취소</button></div>
          </div>}
        </div>
      ) : (
        <div className="actions">
          <div className={'alert ' + (a.status === 'approved' ? 'ok' : 'info')}>
            <b>{a.status === 'approved' ? (a.edits ? '수정 후 승인' : '승인') + '되어 실행 완료' : a.status === 'rejected' ? '반려됨 (' + ((a.reject_reasons || []).find((r: any) => r.code === a.reject_reason)?.label || a.reject_reason) + ')' : a.status}</b>
            {a.decision_note && <><br />메모: {a.decision_note}</>}
            {ex.steps?.length > 0 && <ul style={{ margin: '6px 0 0' }}>{ex.steps.map((s: any, i: number) => <li key={i}>{s.ok ? '성공' : '실패'} <code>{s.action}</code> {JSON.stringify(s.detail)}</li>)}</ul>}
          </div>
          <div className="row"><button className="btn" disabled>승인</button><button className="btn" disabled>반려</button><span className="hint">이미 결정된 카드 — 다시 눌러도 실행되지 않습니다(409 ALREADY_DECIDED).</span>{inqId && <Link to={'/inquiries?id=' + inqId}>문의 #{inqId} 결과 보기</Link>}</div>
        </div>
      )}
    </div>
  );
}
