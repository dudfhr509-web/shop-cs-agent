// 고객 창 목 응답(real 의 /api/customer/* 흉내). 메모리에만 저장하고 새로고침하면 사라진다.
// 보낸 뒤 ~2.5초 뒤에 에이전트 답변이 달린다(처리 중 표시를 보여주려고 일부러 늦춤).
type Order = { order_no: string; items_summary: string; status: string; status_label: string; tracking_no: string | null; expected_arrival: string | null };
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string; order?: Order | null; order_no?: string | null };
// 목 주문(시드 시나리오 고객의 주문 모양 흉내). 고객마다 대표 주문 1~2개
const mk = (order_no: string, items_summary: string, status: string, status_label: string, ordered_at: string, tracking_no: string | null = null, expected_arrival: string | null = null): Order & { ordered_at: string } =>
  ({ order_no, items_summary, status, status_label, tracking_no, expected_arrival, ordered_at });
const ORDERS: Record<number, (Order & { ordered_at: string })[]> = {
  101: [mk('ORD-20261209-0071', '북유럽 식기 세트 외 1건', 'shipping', '배송 중', '2026-12-09T14:10:00+09:00', 'HB-6120-4471-0087', '2026-12-12'), mk('ORD-20261120-0012', '실리콘 주방 집게', 'delivered', '배송 완료', '2026-11-20T09:30:00+09:00')],
  102: [mk('ORD-20261207-0033', '원목 도마', 'delivered', '배송 완료', '2026-12-07T11:00:00+09:00')],
  103: [mk('ORD-20261204-0020', '스테인리스 텀블러', 'delivered', '배송 완료', '2026-12-04T16:20:00+09:00')],
  104: [mk('ORD-20261209-0075', '린넨 앞치마', 'preparing', '상품 준비 중', '2026-12-09T09:40:00+09:00')],
  105: [mk('ORD-20261101-0003', '밀폐용기 세트', 'delivered', '배송 완료', '2026-11-01T13:00:00+09:00')],
};
const orderOf = (cid: number, no?: string | null) => (ORDERS[cid] || []).find((o) => o.order_no === no) || null;
const store: Record<number, { msgs: Msg[]; status: string | null }> = {};
let mid = 100, qid = 20;
const iso = () => new Date().toISOString();

export function customers(items: any[]) {
  return { items: items.slice(0, 5).map((c) => ({ id: c.id, customer_code: c.customer_code, name: c.name, order_count: c.order_count })) };
}
export function orders(cid: number) { return { items: ORDERS[cid] || [] }; }
export function send(b: { customer_id: number; body: string; order_no?: string | null }) {
  const s = (store[b.customer_id] ||= { msgs: [], status: null });
  const inq = ++qid;
  const m: Msg = { id: ++mid, inquiry_id: inq, sent_by: 'customer', order_no: b.order_no || null, body: b.body, created_at: iso() };
  s.msgs.push(m); s.status = 'processing';
  setTimeout(() => {
    s.msgs.push({ id: ++mid, inquiry_id: inq, sent_by: 'agent', order: orderOf(b.customer_id, b.order_no), body: '안녕하세요, 새벽살림상점입니다. 문의 확인했습니다. (예시 답변입니다)', created_at: iso() });
    s.status = 'answered';
  }, 2500);
  return { inquiry_id: inq, message_id: m.id };
}
export function messages(cid: number, after: number) {
  const s = store[cid] || { msgs: [], status: null };
  return { items: s.msgs.filter((x) => x.id > after), inquiry_status: s.status };
}
