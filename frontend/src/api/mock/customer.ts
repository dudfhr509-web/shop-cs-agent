// 고객 창 목 응답(real 의 /api/customer/* 흉내). 메모리에만 저장하고 새로고침하면 사라진다.
// 보낸 뒤 ~2.5초 뒤에 에이전트 답변이 달린다(처리 중 표시를 보여주려고 일부러 늦춤).
type Order = { order_no: string; items_summary: string; status: string; status_label: string; tracking_no: string | null; expected_arrival: string | null };
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string; order?: Order | null };
// 목 주문(시드의 시나리오 고객별 대표 주문 모양만 흉내)
const ORDERS: Record<number, Order> = {
  101: { order_no: '20261209-0071', items_summary: '북유럽 식기 세트 외 1건', status: 'shipping', status_label: '배송 중', tracking_no: 'HB-6120-4471-0087', expected_arrival: '2026-12-12' },
  102: { order_no: '20261207-0033', items_summary: '원목 도마', status: 'delivered', status_label: '배송 완료', tracking_no: null, expected_arrival: null },
};
const store: Record<number, { msgs: Msg[]; status: string | null }> = {};
let mid = 100, qid = 20;
const iso = () => new Date().toISOString();

export function customers(items: any[]) {
  return { items: items.slice(0, 5).map((c) => ({ id: c.id, customer_code: c.customer_code, name: c.name, order_count: c.order_count })) };
}
export function send(b: { customer_id: number; body: string }) {
  const s = (store[b.customer_id] ||= { msgs: [], status: null });
  const inq = ++qid;
  const m: Msg = { id: ++mid, inquiry_id: inq, sent_by: 'customer', body: b.body, created_at: iso() };
  s.msgs.push(m); s.status = 'processing';
  setTimeout(() => {
    s.msgs.push({ id: ++mid, inquiry_id: inq, sent_by: 'agent', order: ORDERS[b.customer_id] || null, body: '안녕하세요, 새벽살림상점입니다. 문의 확인했습니다. (예시 답변입니다)', created_at: iso() });
    s.status = 'answered';
  }, 2500);
  return { inquiry_id: inq, message_id: m.id };
}
export function messages(cid: number, after: number) {
  const s = store[cid] || { msgs: [], status: null };
  return { items: s.msgs.filter((x) => x.id > after), inquiry_status: s.status };
}
