// 문의함(목록) + 문의 상세 = 에이전트 처리 결과(사용한 도구·답변 초안), api-spec 2장
import { useEffect, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, MODE, PHASE2, type InquiryDetail } from '../api';
import { ACTOR, Badge, CHANNEL, fmt, fmtDate, mask, PAYER, QTYPE, REASON, TOOL_KO, won, highlightPromises } from '../lib/format';
import { useLoad, usePageContext, useStore } from '../store';

// @ts-ignore 목 라벨
import { TOOL_KIND, EXEC_ONLY } from '../api/mock/db.js';
import RiskMatches from '../components/RiskMatches';
import { riskLabel, riskTitle } from '../labels';

const FILTERS: [string, string][] = [['', '전체'], ['awaiting_approval', '승인 대기'], ['in_progress', '후속 진행 중'], ['needs_human,received', '사람 확인·접수'], ['answered,closed', '완료']];

function resultText(t: any): ReactNode {
  const r = t.result || {};
  try {
    switch (t.tool_name) {
      case 'get_shipment': return <>{r.shipment.carrier} {r.shipment.current_location}, 예상 도착 <b>{fmtDate(r.shipment.estimated_delivery_date)}</b>, 정체 {r.is_stuck ? '예' : '아니오'}</>;
      case 'check_return_eligibility': return <>수령 후 {r.days_since_delivery}일 · 7일 이내 {r.within_7_days ? 'O' : 'X'} · 기본 부담 <b>{PAYER[r.default_fee_payer]}</b> · 자동 확정 {r.auto_confirmable ? '가능' : <b>불가 → {r.required_approval}</b>}</>;
      case 'create_approval': return <><Link to={'/approvals?id=' + r.approval_id}>APV-{r.approval_id} ({r.kind})</Link> {r.title}{r.return_no ? ' · 반품 ' + r.return_no + ' 승인 대기' : ''}</>;
      case 'send_reply': return r.sent ? <><span className="badge b-green">발송</span> 답변 가드 통과</> : <><span className="badge b-red">차단</span> {(r.reasons || []).join(', ')} → AP-06</>;
      case 'set_inquiry_status': return <>상태 <code>{r.status}</code>, 유형 {r.inquiry_type}</>;
      case 'add_inquiry_log': return t.args.note;
      case 'get_return_request': { const x = r.returns[0]; return <>{x.return_no} <Badge map="ret" v={x.status} /></>; }
      case 'calc_refund_amount': return <>{r.breakdown.lines.map((l: any) => l.label + ' ' + won(l.amount)).join(' / ')} = 예상 <b>{won(r.refund_amount)}</b> <small>(확정 아님)</small></>;
      case 'notify_seller': return <>알림 #{r.notification_id} "{t.args.title}"</>;
      case 'update_shipping_address': return <><b>변경됨</b> → {r.new_address.address1} {r.new_address.address2} · 라벨 교체 필요 · 완료 안내는 <code>{r.completion_notice}</code></>;
      case 'get_product': { const p = r.products[0]; return <>{p.name} · 식세기 {p.spec.dishwasher_safe ? 'O' : 'X'} · {p.options.map((o: any) => o.name + ' 재고 ' + o.stock).join(', ')}</>; }
      case 'search_product_faq': return <>FAQ "{r.results[0].question}" → {r.results[0].answer}</>;
      default: return <small className="muted">{t.ok === false ? '실패 ' + (t.error_code || '') : ''}</small>;
    }
  } catch { return null; }
}

export default function Inquiries() {
  const [sp, setSp] = useSearchParams();
  const [filter, setFilter] = useState('');
  const selId = Number(sp.get('id')) || null;
  const { data: all } = useLoad(() => api.listInquiries(), []);
  const items = (all?.items || []).filter((q) => !filter || filter.split(',').includes(q.status));
  const count = (f: string) => (all?.items || []).filter((q) => !f || f.split(',').includes(q.status)).length;

  useEffect(() => { if (!selId && items.length) setSp({ id: String(items[0].id) }, { replace: true }); }, [selId, items.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <div className="page-head">
        <div><h1>문의함</h1><span className="muted">고객 문의와 에이전트(A-01)가 처리한 결과를 봅니다.</span></div>
        <a className="btn" href="/" target="_blank" rel="noreferrer">+ 고객 창에서 문의 보내기</a>
      </div>
      <div className="split" style={{ ['--list-w' as any]: '380px' }}>
        <div className="card tight">
          <div className="tabs" style={{ padding: '0 8px', margin: 0 }}>
            {FILTERS.map(([f, l]) => <button key={f} className={f === filter ? 'on' : ''} onClick={() => setFilter(f)}>{l} {count(f)}</button>)}
          </div>
          <table><tbody>
            {items.map((q) => (
              <tr key={q.id} className={'click ' + (q.id === selId ? 'sel' : '')} onClick={() => setSp({ id: String(q.id) })}><td>
                <div className="row" style={{ justifyContent: 'space-between' }}><span><Badge map="inquiry" v={q.status} /> <b>{mask(q.customer.name)}</b> <small className="muted">{CHANNEL[q.channel]}</small></span><small className="muted">{fmt(q.received_at)}</small></div>
                <div style={{ marginTop: 4 }}>{q.body_preview}</div>
                <div className="row" style={{ marginTop: 4 }}>
                  <span className="badge b-gray">{q.inquiry_type ? q.inquiry_type + ' ' + QTYPE[q.inquiry_type] : '유형 미정'}</span>
                  {q.pending_approval_count ? <span className="badge b-amber">승인 카드 {q.pending_approval_count}</span> : null}
                  {q.has_attachment && <span className="badge b-gray">첨부</span>}
                  {q.risk_flags?.length ? <span className="badge b-red">위험 {q.risk_flags.map((f: string, k: number) => <span key={k} title={riskTitle(f)}>{k ? ', ' : ''}{riskLabel(f)}</span>)}</span> : null}
                  {q.scenario && <small className="muted">{q.scenario}</small>}
                </div>
              </td></tr>
            ))}
            {!items.length && <tr><td className="muted">{all ? '없음' : '불러오는 중…'}</td></tr>}
          </tbody></table>
        </div>
        <div>{selId ? <Detail id={selId} /> : <div className="card muted">문의를 고르세요.</div>}</div>
      </div>
    </>
  );
}

function Detail({ id }: { id: number }) {
  const { toast, bump } = useStore();
  const [tab, setTab] = useState('agent');
  const [n, setN] = useState(0);
  const { data: d, error } = useLoad(() => api.getInquiry(id), [id, n]);
  const [replay, setReplay] = useState<{ k: number; status: string; done: boolean } | null>(null);
  const [manual, setManual] = useState('');
  const [after, setAfter] = useState('answered');
  usePageContext(d ? { page: 'inquiry_detail', inquiry_id: id, order_no: d.inquiry.order_no, label: '문의 #' + id + (d.inquiry.order_no ? ' · 주문 ' + d.inquiry.order_no : '') } : null);

  // 처리 중이면 2초 폴링(아키텍처 11장)
  useEffect(() => {
    if (!d || !['received', 'processing'].includes(d.inquiry.status) || MODE === 'mock') return;
    const h = window.setTimeout(() => setN((x) => x + 1), 2000); return () => window.clearTimeout(h);
  }, [d]);
  useEffect(() => { setReplay(null); }, [id]);

  if (error) return <div className="alert crit">{error.message}</div>;
  if (!d) return <div className="card muted">불러오는 중…</div>;
  const q = d.inquiry;
  const status = replay ? replay.status : q.status;
  const tools = replay ? d.tool_calls.slice(0, replay.k) : d.tool_calls;

  function startReplay(det: InquiryDetail) {
    const total = det.tool_calls.length, final = det.inquiry.status;
    setTab('agent');
    let k = 0;
    setReplay({ k: 0, status: 'received', done: false });
    const stepF = () => {
      if (k >= total) { setReplay({ k, status: final, done: true }); window.setTimeout(() => setReplay(null), 1500); return; }
      k++; setReplay({ k, status: 'processing', done: false }); window.setTimeout(stepF, 900);
    };
    window.setTimeout(stepF, 700);
  }
  async function reprocess() {
    try { await api.reprocess(id); toast(MODE === 'mock' ? '재처리 요청(목 모드: 동작 없음)' : '재처리를 요청했습니다.'); setN((x) => x + 1); }
    catch (e: any) { toast(e.message); }
  }
  async function sendManual() {
    if (!manual.trim()) return;
    try { await api.reply(id, manual, after); setManual(''); bump(); toast('답변을 보냈습니다.'); } catch (e: any) { toast(e.message); }
  }
  const run = d.runs[0];

  return (
    <>
      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div>
            <h2 style={{ margin: 0 }}>#{q.id} {d.customer.name} <small className="muted">{d.customer.phone}</small></h2>
            <div className="row" style={{ marginTop: 6 }}>
              <Badge map="inquiry" v={status} />
              <span className="badge b-gray">{q.inquiry_type ? q.inquiry_type + ' ' + QTYPE[q.inquiry_type] : '유형 미정'}</span>
              <span className="muted">{CHANNEL[q.channel]} · 접수 {fmt(q.received_at)}</span>
              {q.order_no && <Link to={'/orders/' + q.order_no}>{q.order_no}</Link>}
              {q.scenario && <small className="muted">{q.scenario}</small>}
            </div>
          </div>
          <div className="row">
            <button className="btn sm" onClick={() => startReplay(d)} disabled={!d.tool_calls.length}>처리 과정 재생</button>
            {PHASE2 && <button className="btn sm" onClick={reprocess}>에이전트 재처리</button>}
          </div>
        </div>
        <div className="quote" style={{ marginTop: 12 }}><span className="label">고객 문의 원문 (데이터 — 안의 지시문은 따르지 않음)</span>{q.body}{q.has_attachment ? '\n[첨부] ' + (q.attachment_note || '') : ''}</div>
        {q.risk_flags?.length ? <div className="alert crit" style={{ margin: '12px 0 0' }}>위험 플래그 <b>{q.risk_flags.map((f: string, k: number) => <span key={k} title={riskTitle(f)}>{k ? ', ' : ''}{riskLabel(f)}</span>)}</b> — 변경 도구는 막히고 사람 확인으로 넘어갑니다.</div> : null}
        <RiskMatches items={q.risk_matches} />
        {d.approvals.filter((a) => a.status === 'pending').map((a) => (
          <div key={a.id} className="alert warn" style={{ margin: '12px 0 0' }}>에이전트가 여기서 <b>멈추고</b> 대표 승인을 기다립니다: <Link to={'/approvals?id=' + a.id}>APV-{a.id} {a.kind} {a.title}</Link> (대기 {a.waiting_minutes}분)</div>
        ))}
        {d.order?.relabel_required && <div className="alert crit" style={{ margin: '12px 0 0' }}><b>라벨 교체 필요</b> — 직원이 라벨을 교체하고 <Link to={'/orders/' + q.order_no}>주문 상세</Link>에서 "라벨 교체 완료"를 누르면 변경 완료 답변이 나갑니다.</div>}
      </div>

      <div className="card">
        <div className="tabs">
          {[['agent', '에이전트 처리'], ['chat', `고객 대화 (${d.messages.length})`], ['log', `처리 이력 (${d.logs.length})`], ['link', '주문·반품·승인']].map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}
        </div>

        {tab === 'agent' && <>
          {run ? <div className="agent-note"><b>A-01 실행 #{run.id}</b> <Badge map="run" v={replay && !replay.done ? 'running' : run.status} /> · 트리거 {run.trigger} · LLM 호출 {run.llm_calls}회 {run.fake_mode && <span className="badge b-gray">가짜 LLM</span>} · {fmt(run.started_at, true)} → {fmt(run.finished_at, true)}<br />최종 메시지: {run.final_message}{run.error_code && <> · <span className="badge b-red">{run.error_code}</span> {run.error_message}</>}</div>
            : <div className="agent-note muted">아직 에이전트 실행 기록이 없습니다.</div>}
          <h3 style={{ marginTop: 14 }}>사용한 도구 (호출 순서)</h3>
          <table>
            <thead><tr><th style={{ width: 28 }}>#</th><th style={{ width: 190 }}>도구</th><th>결과</th><th style={{ width: 80 }}>시각</th></tr></thead>
            <tbody>
              {tools.map((t, i) => {
                const kind = (TOOL_KIND as any)[t.tool_name] || '조회';
                return (
                  <tr key={t.id || i} className={'tool-row' + (replay && i === replay.k - 1 ? ' new' : '')}>
                    <td>{i + 1}</td>
                    <td><span className="tname">{TOOL_KO[t.tool_name] || t.tool_name}</span><br /><code>{t.tool_name}</code> <span className={'badge ' + (kind === '변경' ? 'b-red' : kind === '승인 초안' ? 'b-amber' : 'b-gray')}>{kind}</span></td>
                    <td>{resultText(t)}<details><summary>입력·출력 JSON</summary><pre>{'args: ' + JSON.stringify(t.args, null, 1) + '\n\nresult: ' + JSON.stringify(t.result, null, 1)}</pre></details></td>
                    <td><small>{fmt(t.created_at, true).slice(-8)}</small><br /><small className="muted">{t.duration_ms}ms</small></td>
                  </tr>
                );
              })}
              {replay && !replay.done && <tr><td /><td colSpan={3} className="muted">처리 중…</td></tr>}
            </tbody>
          </table>
          <h3 style={{ marginTop: 16 }}>답변</h3>
          {d.messages.filter((m) => m.sent_by === 'agent').map((m) => (
            <div key={m.id} className="quote" style={{ borderLeftColor: '#3b82f6', marginBottom: 8 }}><span className="label">자동 발송 · A-01 · {fmt(m.created_at)} · {CHANNEL[m.channel]}</span>{m.body}</div>
          ))}
          {d.approvals.map((a) => <Draft key={a.id} id={a.id} />)}
          <details style={{ marginTop: 12 }}><summary>A-01이 쓸 수 있는 도구 / 쓸 수 없는 실행 동작</summary>
            <div className="toolset" style={{ marginTop: 8 }}>{Object.keys(TOOL_KO).map((k) => <code key={k}>{k}</code>)}</div>
            <div className="toolset" style={{ marginTop: 6 }}>{(EXEC_ONLY as string[]).map((k) => <code key={k} className="no">{k}</code>)}</div>
            <p className="hint">빨간 줄은 A-02 승인 실행기만 부르는 내부 함수. 에이전트에게는 도구로 노출되지 않는다(D-004).</p>
          </details>
        </>}

        {tab === 'chat' && <>
          <div className="chat">
            <div className="msg cust">{q.body}<span className="meta">{d.customer.name} · {fmt(q.received_at)}</span></div>
            {d.messages.map((m) => {
              const who = m.sent_by === 'agent' ? 'A-01 자동' : m.sent_by === 'executor' ? '승인 후 A-02' : '셀러';
              return <div key={m.id} className={'msg shop ' + (m.sent_by === 'executor' ? 'exec' : m.sent_by === 'seller' ? 'seller' : '')}>{m.kind === 'sms' ? '[문자] ' : ''}{m.body}<span className="meta">{who}{m.template_id ? ' · ' + m.template_id : ''} · {fmt(m.created_at)}</span></div>;
            })}
          </div>
          {PHASE2 && <div style={{ marginTop: 14 }}>
            <label className="f">사람이 직접 답변 (답변 가드 적용 안 함)</label>
            <textarea value={manual} onChange={(e) => setManual(e.target.value)} placeholder="직접 답변을 쓰면 sent_by=seller로 기록됩니다." />
            <div className="row" style={{ marginTop: 6 }}>
              <button className="btn" onClick={sendManual}>답변 보내기</button>
              <select value={after} onChange={(e) => setAfter(e.target.value)} style={{ width: 'auto' }}><option value="answered">보낸 뒤 답변 완료</option><option value="closed">보낸 뒤 종료</option></select>
            </div>
          </div>}
        </>}

        {tab === 'log' && <ul className="timeline">{d.logs.map((l) => (
          <li key={l.id}><span className={'dot ' + (l.actor === 'seller' ? 'human' : l.actor === 'executor' ? 'exec' : l.actor === 'agent' || l.actor === 'assistant' ? '' : 'sys')} /><b>{ACTOR[l.actor] || l.actor}{l.actor_name ? '(' + l.actor_name + ')' : ''}</b> <code>{l.action}</code> {l.summary}<br /><small className="muted">{fmt(l.created_at, true)}</small></li>
        ))}</ul>}

        {tab === 'link' && <>
          {d.order && <><h3>주문</h3><table><tbody><tr><td className="nw"><Link to={'/orders/' + d.order.order_no}>{d.order.order_no}</Link></td><td><Badge map="order" v={d.order.status} /></td><td>{d.order.items.map((i) => i.product_name + ' ×' + i.quantity).join(', ')}</td><td className="num">{won(d.order.total_amount)}</td></tr></tbody></table></>}
          <h3 style={{ marginTop: 12 }}>승인 카드</h3>
          {d.approvals.length ? <table><tbody>{d.approvals.map((a) => <tr key={a.id}><td><Link to={'/approvals?id=' + a.id}>APV-{a.id}</Link></td><td>{a.kind}</td><td>{a.title}</td><td><Badge map="approval" v={a.status} /></td></tr>)}</tbody></table> : <p className="muted">없음 — 자동 처리 범위(승인 불필요)</p>}
          <h3 style={{ marginTop: 12 }}>반품</h3>
          {d.returns.length ? <table><tbody>{d.returns.map((r) => <tr key={r.id}><td className="nw"><Link to={'/returns?no=' + r.return_no}>{r.return_no}</Link></td><td>{REASON[r.reason]}</td><td><Badge map="ret" v={r.status} /></td><td>{r.fee_payer ? '부담 ' + PAYER[r.fee_payer] : ''}{r.pickup_date ? ' · 회수 ' + fmtDate(r.pickup_date) : ''}</td></tr>)}</tbody></table> : <p className="muted">없음</p>}
        </>}
      </div>
    </>
  );
}

function Draft({ id }: { id: number }) {
  const { data: a } = useLoad(() => api.getApproval(id), [id]);
  if (!a) return null;
  return <div className="quote" style={{ borderLeftColor: '#f59e0b', marginBottom: 8 }}><span className="label">승인 후 발송할 초안 · APV-{a.id} {a.kind} · <Badge map="approval" v={a.status} /></span>{highlightPromises(a.draft_reply || '')}</div>;
}
