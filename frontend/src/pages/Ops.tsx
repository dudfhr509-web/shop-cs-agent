// 당일 출고(P-05) · 반품·검수(SC-03) · 상품 상세, api-spec 4장
import { Fragment, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, PHASE2 } from '../api';
import { Badge, fmt, fmtDate, PAYER, REASON, won } from '../lib/format';
import { useLoad, usePageContext, useStore } from '../store';
import type { Return } from '../types';

export function ShippingToday() {
  const { data: d } = useLoad(() => api.shippingToday(), []);
  const { bump, toast } = useStore();
  usePageContext({ page: 'shipping_today', label: '당일 출고' });
  // 주문 상세와 같은 API(POST /api/orders/{no}/relabel-done)
  async function relabel(no: string) {
    try { const r = await api.relabelDone(no); toast('라벨 교체 완료 — 고객에게 변경 완료 답변을 보냈습니다' + (r.closed_inquiry_ids?.length ? ` (문의 #${r.closed_inquiry_ids.join(', #')} 종료)` : '')); bump(); }
    catch (e: any) { toast(e.code + ': ' + e.message); }
  }
  if (!d) return <div className="muted">불러오는 중…</div>;
  const need = d.to_ship.filter((x: any) => x.relabel_required);
  return (
    <>
      <div className="page-head"><div><h1>당일 출고 목록</h1><span className="muted">{fmtDate(d.date)} · 출고 마감 {d.cutoff} · 집하 17:00</span></div><Link className="btn" to="/dashboard">알림 보기</Link></div>
      {need.length ? <div className="alert crit"><b>라벨 교체 필요 {need.length}건</b> — 포장 후 주소가 바뀐 주문입니다. 송장을 다시 출력해 교체한 뒤 "라벨 교체 완료"를 눌러 주세요.</div>
        : <div className="alert ok">라벨 교체가 필요한 주문이 없습니다.</div>}
      <div className="card tight"><table>
        <thead><tr><th>주문번호</th><th>상태</th><th>받는 사람</th><th>주소</th><th>상품</th><th>표시</th></tr></thead>
        <tbody>{d.to_ship.map((x: any) => (
          <tr key={x.order_no} style={x.relabel_required ? { background: '#fef2f2' } : undefined}>
            <td><Link to={'/orders/' + x.order_no}><b>{x.order_no}</b></Link></td><td><Badge map="order" v={x.status} /></td><td className="nw">{x.recipient_name}</td><td>{x.address1}</td><td>{String(x.items_summary || '').replace(/ 외 0건$/, '')}</td>
            <td className="nw">{x.relabel_required && <><Link className="badge b-red" to={'/orders/' + x.order_no}>라벨 교체 필요</Link> <button className="btn sm primary" onClick={() => relabel(x.order_no)}>라벨 교체 완료</button></>}</td>
          </tr>))}</tbody></table></div>
      <div className="card"><h2>출고 제외 (오늘 취소된 발송 전 주문)</h2>
        <table><thead><tr><th>주문번호</th><th>사유</th><th>취소 시각</th></tr></thead>
          <tbody>{d.excluded.map((x: any) => <tr key={x.order_no}><td>{x.order_no}</td><td><Badge map="order" v={x.reason} /></td><td>{fmt(x.cancelled_at)}</td></tr>)}</tbody></table></div>
    </>
  );
}

export function Returns() {
  const { toast, bump } = useStore();
  const [sp] = useSearchParams();
  const hl = sp.get('no');
  const { data } = useLoad(() => api.listReturns(), []);
  const { data: apv } = useLoad(() => api.listApprovals('pending'), []);
  const [sel, setSel] = useState<Return | null>(null);
  const [res, setRes] = useState('ok');
  const [note, setNote] = useState('포장 상태 양호');
  const [out, setOut] = useState<any>(null);
  usePageContext({ page: 'returns', return_no: hl, label: hl ? '반품 ' + hl : '반품·검수' });

  async function pick(r: Return) {
    try { await api.pickedUp(r); toast(r.return_no + ' 회수 완료(검수 대기)'); bump(); } catch (e: any) { toast(e.code + ': ' + e.message); }
  }
  async function save() {
    if (!sel) return;
    try { const o = await api.inspection(sel, res, note); setSel(null); setOut(o); bump(); } catch (e: any) { toast(e.code + ': ' + e.message); }
  }
  return (
    <>
      <div className="page-head"><div><h1>반품·검수</h1><span className="muted">회수 완료 처리(가상 택배)와 검수 결과 입력. 반품 검수에 "이상 없음/불량 확인"을 넣으면 AP-03 환불 카드가 자동으로 생깁니다.</span></div></div>
      <div className="card tight"><table>
        <thead><tr><th>반품번호</th><th>주문</th><th>상품</th><th>사유</th><th>상태</th><th>부담</th><th>회수</th><th>처리</th></tr></thead>
        <tbody>{(data?.items || []).map((r) => {
          const ap = (apv?.items || []).find((a) => a.order_no === r.order_no && ['AP-01', 'AP-02', 'AP-03'].includes(a.kind));
          return (
            <tr key={r.return_no} style={r.return_no === hl ? { background: '#f5f3ff' } : undefined}>
              <td className="nw"><b>{r.return_no}</b></td><td><Link to={'/orders/' + r.order_no}>{r.order_no}</Link></td>
              <td>{r.items.map((i, k) => <div key={k}>{i.product_name} ×{i.quantity} ({won(i.unit_price)})</div>)}</td>
              <td>{REASON[r.reason]}</td>
              <td><Badge map="ret" v={r.status} />{r.refund_amount !== null && <><br /><small>환불 {won(r.refund_amount)}</small></>}</td>
              <td>{r.fee_payer ? PAYER[r.fee_payer] + (r.return_shipping_fee ? ' ' + won(r.return_shipping_fee) : '') : '-'}</td>
              <td>{r.pickup_date ? fmtDate(r.pickup_date) + ' 예정' : '-'}{r.picked_up_at && <><br /><small>{fmt(r.picked_up_at)} 회수 완료</small></>}</td>
              <td>
                {r.status === 'picked_up' && <button className="btn sm primary" onClick={() => { setSel(r); setOut(null); }}>검수 결과 입력</button>}
                {r.status === 'pickup_scheduled' && PHASE2 && <button className="btn sm" onClick={() => pick(r)}>회수 완료 처리</button>}
                {['pending_approval', 'refund_pending'].includes(r.status) && ap && <Link className="btn sm" to={'/approvals?id=' + ap.id}>{ap.kind} 카드 승인 대기</Link>}
              </td>
            </tr>);
        })}</tbody></table></div>
      {sel && (
        <div className="card" style={{ maxWidth: 640 }}><h2>검수 결과 입력 — {sel.return_no}</h2>
          <p className="muted" style={{ marginTop: 0 }}>{sel.items.map((i) => i.product_name).join(', ')} · {REASON[sel.reason]} · 회수 {fmt(sel.picked_up_at)}</p>
          <div className="row">
            {[['ok', '이상 없음'], ['defect_confirmed', '불량 확인'], ['customer_damage', '고객 과실 손상 (카드 없음, 사람 판단 알림)']].map(([v, l]) => <label key={v}><input type="radio" name="res" checked={res === v} onChange={() => setRes(v)} /> {l}</label>)}
          </div>
          <label className="f">메모</label><input type="text" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="row" style={{ marginTop: 10 }}><button className="btn primary" onClick={save}>저장</button><button className="btn" onClick={() => setSel(null)}>취소</button></div>
        </div>)}
      {out && (out.approval
        ? <div className="alert ok">검수 저장 → 반품 <Badge map="ret" v={out.return.status} /> · <b>AP-03 카드 생성됨</b>: <Link to={'/approvals?id=' + out.approval.id}>APV-{out.approval.id} {out.approval.title} →</Link></div>
        : <div className="alert warn">검수 저장 → 반품 <Badge map="ret" v={out.return.status} /> · 카드 없음(사람 판단 필요 알림)</div>)}
    </>
  );
}

export function Products() {
  const [sp, setSp] = useSearchParams();
  const { data: list } = useLoad(() => api.listProducts(), []);
  const id = Number(sp.get('id')) || list?.items[0]?.id || 0;
  const { data: p, error: pErr } = useLoad(() => (id ? api.getProduct(id) : Promise.resolve(null)), [id]);
  usePageContext(id ? { page: 'products', product_id: id, label: p ? '상품 ' + p.name : '상품' } : null);
  return (
    <>
      <div className="page-head"><div><h1>상품 상세</h1><span className="muted">옵션별 재고·스펙·FAQ (A-01이 상품 문의에 쓰는 데이터)</span></div></div>
      <div className="split" style={{ ['--list-w' as any]: '260px' }}>
        <div className="card tight"><table><tbody>{(list?.items || []).map((x: any) => (
          <tr key={x.id} className={'click ' + (x.id === id ? 'sel' : '')} onClick={() => setSp({ id: String(x.id) })}><td><b>{x.name}</b><br /><small className="muted">{x.sku_code} · {won(x.price)} · 재고 {x.total_stock}</small></td></tr>))}</tbody></table></div>
        <div>{p ? (
          <div className="card"><h2>{p.name} <small className="muted">{p.sku_code}</small></h2>
            <dl className="kv"><dt>가격</dt><dd>{won(p.price)}</dd>
              {p.spec && <><dt>스펙</dt><dd>{[p.spec.size, p.spec.material, p.spec.capacity_ml ? p.spec.capacity_ml + 'ml' : null, '식세기 ' + (p.spec.dishwasher_safe ? 'O' : 'X'), '전자레인지 ' + (p.spec.microwave_safe ? 'O' : 'X'), p.spec.origin].filter(Boolean).join(' · ')}</dd></>}
              {p.description && <><dt>설명</dt><dd>{p.description}</dd></>}</dl>
            <h3 style={{ marginTop: 12 }}>옵션별 재고</h3>
            <table><thead><tr><th>옵션</th><th className="num">추가금</th><th className="num">재고</th><th>입고 메모(내부)</th></tr></thead>
              <tbody>{(p.options || []).map((o: any) => <tr key={o.id}><td>{o.name}</td><td className="num">{won(o.extra_price)}</td><td className="num">{o.stock === 0 ? <span className="badge b-red">품절</span> : o.stock}</td><td>{o.restock_note || '-'}</td></tr>)}</tbody></table>
            {(p.faqs || []).length > 0 && <><h3 style={{ marginTop: 12 }}>FAQ</h3><dl className="kv">{p.faqs.map((f: any) => <Fragment key={f.id}><dt>Q</dt><dd><b>{f.question}</b><br />{f.answer}</dd></Fragment>)}</dl></>}
          </div>) : <div className="card muted">{pErr ? pErr.message : '불러오는 중…'}</div>}</div>
      </div>
    </>
  );
}
