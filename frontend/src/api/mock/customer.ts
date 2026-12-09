// 고객 창 목 응답(real 의 /api/customer/* 흉내). 메모리에만 저장하고 새로고침하면 사라진다.
// 보낸 뒤 ~2.5초 뒤에 에이전트 답변이 달린다(처리 중 표시를 보여주려고 일부러 늦춤).
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string };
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
    s.msgs.push({ id: ++mid, inquiry_id: inq, sent_by: 'agent', body: '안녕하세요, 새벽살림상점입니다. 문의 확인했습니다. (목 모드 예시 답변입니다. 실제 답변은 API 모드에서 에이전트가 작성합니다.)', created_at: iso() });
    s.status = 'answered';
  }, 2500);
  return { inquiry_id: inq, message_id: m.id };
}
export function messages(cid: number, after: number) {
  const s = store[cid] || { msgs: [], status: null };
  return { items: s.msgs.filter((x) => x.id > after), inquiry_status: s.status };
}
