// 주문 조회 + 주문 상세(라벨 교체 완료 버튼 SC-04), api-spec 4장
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, MODE } from '../api';
import { Badge, fmt, fmtDate, mask, QTYPE, REASON, won } from '../lib/format';
import { useLoad, usePageContext, useStore } from '../store';

const QUICK = ['ORD-20261209-0044', 'ORD-20261210-0087', 'ORD-20261204-0031', 'ORD-20261201-0012', 'ORD-20261204-0052', 'ORD-20261207-0071'];

export function Orders() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const q = sp.get('q') || '';
  const [text, setText] = useState(q);
  useEffect(() => setText(q), [q]);
  const { data } = useLoad(() => api.listOrders(q || undefined), [q]);
  const go = () => setSp(text.trim() ? { q: text.trim() } : {});
  return (
    <>
      <div className="page-head"><div><h1>주문 조회</h1><span className="muted">주문번호·고객명으로 찾습니다.{MODE === 'real' ? ' (1차: 주문 목록 API가 없어 문의·반품·당일 출고에 나온 주문만 보입니다)' : ''}</span></div></div>
      <div className="card"><div className="row">
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') go(); }} placeholder="주문번호 또는 고객명 (예: 0044, 최하린)" style={{ maxWidth: 340 }} />
        <button className="btn primary" onClick={go}>검색</button></div></div>
      <div className="card tight"><table>
        <thead><tr><th>주문번호</th><th>상태</th><th>고객</th><th>상품</th><th className="num">결제 금액</th><th>결제</th><th>발송</th><th>표시</th></tr></thead>
        <tbody>
          {(data?.items || []).map((o: any) => (
            <tr key={o.order_no} className="click" onClick={() => nav('/orders/' + o.order_no)}>
              <td className="nw"><b>{o.order_no}</b></td><td><Badge map="order" v={o.status} /></td><td className="nw">{mask(o.customer.name)}</td><td>{o.items_summary}</td>
              <td className="num">{won(o.total_amount)}</td><td>{fmt(o.paid_at)}</td><td>{fmt(o.shipped_at)}</td>
              <td>{o.relabel_required && <span className="badge b-red">라벨 교체 필요</span>} {o.open_return_count ? <span className="badge b-amber">반품 {o.open_return_count}</span> : null}</td>
            </tr>))}
          {data && !data.items.length && <tr><td colSpan={8} className="muted">결과 없음</td></tr>}
        </tbody></table></div>
    </>
  );
}

export function OrderDetail() {
  const { no = '' } = useParams();
  const { toast, bump } = useStore();
  const { data: o, error } = useLoad(() => api.getOrder(no), [no]);
  const [busy, setBusy] = useState(false);
  usePageContext({ page: 'order_detail', order_no: no, label: '주문 ' + no });

  async function relabel() {
    setBusy(true);
    try { const r = await api.relabelDone(no); toast(`라벨 교체 완료 — 문의 #${r.closed_inquiry_ids.join(',') || '-'} 종료, 완료 답변 발송`); bump(); }
    catch (e: any) { toast(e.code + ': ' + e.message); }
    finally { setBusy(false); }
  }
  const head = (
    <div className="page-head">
      <div><Link to="/orders">← 주문 조회</Link><h1>{no} {o && <Badge map="order" v={o.status} />}</h1>{o && <span className="muted">{o.customer.name} · 결제 {fmt(o.paid_at)}</span>}</div>
      <div className="row">{QUICK.map((n) => <Link key={n} className={'btn sm ' + (n === no ? 'primary' : '')} to={'/orders/' + n}>{n.slice(-9)}</Link>)}</div>
    </div>
  );
  if (error) return <>{head}<div className="card">주문이 없습니다 ({error.code}).</div></>;
  if (!o) return <>{head}<div className="muted">불러오는 중…</div></>;
  const hist = o.address_history as any[] | undefined;
  const s = o.shipment;
  return (
    <>
      {head}
      {o.relabel_required ? (
        <div className="relabel"><h2>라벨 교체 필요</h2>
          <p style={{ margin: '0 0 8px' }}>포장 완료 후 배송지가 바뀌었습니다. 박스에 붙은 송장은 <b>옛 주소</b>입니다. 17:00 집하 전에 송장을 다시 출력해 교체한 뒤 아래 버튼을 눌러 주세요.</p>
          {hist && <div className="row"><span className="addr-old">{hist[0].address.address1} {hist[0].address.address2}</span> → <b>{o.recipient?.address1} {o.recipient?.address2}</b></div>}
          <div className="row" style={{ marginTop: 12 }}><button className="btn primary" disabled={busy} onClick={relabel}>라벨 교체 완료</button>
            <span className="hint">누르면 고객에게 "배송지 변경 완료" 답변(TPL_ADDRESS_CHANGED)이 발송되고 연결된 문의가 종료됩니다. 승인이 아니라 작업 완료 확인이라 대표·직원 모두 누를 수 있습니다.</span></div>
        </div>
      ) : hist ? <div className="alert ok">라벨 교체 완료 — 배송지 변경 완료 답변 발송됨.</div> : null}
      <div className="grid2">
        <div className="card"><h2>주문 상품</h2>
          <table><thead><tr><th>상품</th><th>옵션</th><th className="num">단가</th><th className="num">수량</th><th className="num">금액</th></tr></thead><tbody>
            {o.items.map((i, k) => <tr key={k}><td>{i.product_name}</td><td>{i.option_name}</td><td className="num">{won(i.unit_price)}</td><td className="num">{i.quantity}</td><td className="num">{won(i.line_total)}</td></tr>)}
            <tr><td colSpan={4}>상품 합계</td><td className="num">{won(o.items_total)}</td></tr>
            <tr><td colSpan={4}>배송비{o.shipping_fee === 0 ? ' (3만원 이상 무료)' : ''}</td><td className="num">{won(o.shipping_fee)}</td></tr>
            <tr><td colSpan={4}><b>결제 금액</b></td><td className="num"><b>{won(o.total_amount)}</b></td></tr>
          </tbody></table>
          <dl className="kv" style={{ marginTop: 12 }}><dt>결제</dt><dd>{fmt(o.paid_at)}</dd><dt>포장</dt><dd>{fmt(o.packed_at)}</dd><dt>발송</dt><dd>{fmt(o.shipped_at)}</dd><dt>수령</dt><dd>{fmt(o.delivered_at)}</dd></dl>
        </div>
        <div className="card"><h2>배송지</h2>
          {o.recipient && <dl className="kv"><dt>받는 사람</dt><dd>{o.recipient.name} · {o.recipient.phone}</dd><dt>주소</dt><dd>({o.recipient.zip}) {o.recipient.address1} {o.recipient.address2}</dd></dl>}
          {hist && <><h3 style={{ marginTop: 12 }}>배송지 변경 이력</h3><table><tbody>{hist.map((x, i) => <tr key={i}><td>{fmt(x.at)}</td><td>{i === 0 ? <span className="addr-old">{x.address.address1} {x.address.address2}</span> : <b>{x.address.address1} {x.address.address2}</b>}</td><td><small>{x.by}</small></td></tr>)}</tbody></table></>}
          {s && <><h3 style={{ marginTop: 12 }}>배송</h3>
            <dl className="kv"><dt>송장</dt><dd>{s.carrier} {s.tracking_no} <span className="badge b-gray">{s.status}</span></dd><dt>현재 위치</dt><dd>{s.current_location}</dd><dt>예상 도착</dt><dd>{fmtDate(s.estimated_delivery_date)}</dd></dl>
            {s.events.length > 0 && <ul className="timeline" style={{ marginTop: 8 }}>{s.events.map((e, i) => <li key={i}><span className="dot sys" />{fmt(e.occurred_at)} {e.location} — {e.description}</li>)}</ul>}</>}
        </div>
      </div>
      <div className="grid2">
        <div className="card"><h2>연결된 문의</h2>
          {o.inquiries?.length ? <table><tbody>{o.inquiries.map((q) => <tr key={q.id}><td><Link to={'/inquiries?id=' + q.id}>문의 #{q.id}</Link></td><td>{q.inquiry_type} {QTYPE[q.inquiry_type]}</td><td><Badge map="inquiry" v={q.status} /></td><td>{fmt(q.received_at)}</td></tr>)}</tbody></table> : <p className="muted">없음</p>}</div>
        <div className="card"><h2>반품</h2>
          {o.returns?.length ? <table><tbody>{o.returns.map((r) => <tr key={r.return_no}><td className="nw"><Link to={'/returns?no=' + r.return_no}>{r.return_no}</Link></td><td>{REASON[r.reason]}</td><td><Badge map="ret" v={r.status} /></td><td>{r.items.map((i) => i.product_name).join(', ')}</td></tr>)}</tbody></table> : <p className="muted">없음</p>}</div>
      </div>
    </>
  );
}
