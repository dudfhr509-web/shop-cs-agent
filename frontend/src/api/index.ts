// API 레이어 하나. 화면은 이 파일만 부른다. VITE_API_MODE=mock(기본) | real (아키텍처 11장)
import { http, qs, TOKEN_KEY } from './client';
// @ts-ignore 목 데이터는 JS(시안에서 옮김)
import * as DB from './mock/db.js';
import * as MA from './mock/assistant';
import * as MC from './mock/customer';
import * as MP from './mock/compare';
import type {
  Approval, ApprovalSummary, Clock, CompareResult, Customer, Inquiry, InquirySummary, Order, Page, PageContext, Return,
  TurnCreated, TurnEvents, User,
} from '../types';

export const MODE: 'mock' | 'real' = import.meta.env.VITE_API_MODE === 'real' ? 'real' : 'mock';
const MOCK: any = (DB as any).API;

// 목은 동기 함수라 Promise 로 감싸고, 약간 늦춰 실제와 비슷하게 만든다
function m<T>(fn: () => T): Promise<T> {
  return new Promise((ok, fail) => setTimeout(() => { try { ok(fn()); } catch (e) { fail(e); } }, 60));
}

export interface InquiryDetail { inquiry: Inquiry; customer: Customer; order: Order | null; runs: any[]; tool_calls: any[]; messages: any[]; logs: any[]; approvals: ApprovalSummary[]; returns: Return[] }
// 1차 backend 에 없는 2차 기능(1차-범위 8장). real 모드에서 이 기능의 버튼은 숨기고, 화면이 쓰는 값은 1차 API로 만든다.
export const PHASE2 = MODE === 'mock';

// GET /api/dashboard 대신 1차 API로 같은 모양을 만든다(대시보드는 2차)
async function composeDashboard(): Promise<any> {
  const [inq, apv, noti, clock, rets] = await Promise.all([
    http<Page<InquirySummary>>('GET', '/inquiries?size=100'), http<Page<ApprovalSummary>>('GET', '/approvals?status=pending&size=100'),
    http<Page<any>>('GET', '/notifications?size=100'), http<Clock>('GET', '/clock'), http<Page<Return>>('GET', '/returns?size=100'),
  ]);
  const by: Record<string, number> = { received: 0, processing: 0, answered: 0, in_progress: 0, awaiting_approval: 0, needs_human: 0, closed: 0 };
  inq.items.forEach((q) => { by[q.status] = (by[q.status] || 0) + 1; });
  return {
    inquiries_by_status: by, pending_approvals: apv.total ?? apv.items.length,
    unread_notifications: noti.unread_count ?? noti.items.filter((n: any) => !n.is_read).length,
    in_progress: rets.items.filter((r) => ['pickup_scheduled', 'picked_up', 'refund_pending'].includes(r.status)).map((r) => ({ type: 'return', id: r.id, return_no: r.return_no, order_no: r.order_no, status: r.status, since: r.updated_at })),
    llm_usage: null, agent: null, clock,
  };
}
// GET /api/orders 대신: 문의·반품·당일 출고에 나온 주문을 GET /api/orders/{no} 로 모은다(주문 목록은 2차)
async function composeOrders(q?: string): Promise<Page<any>> {
  const [inq, rets, ship] = await Promise.all([http<Page<InquirySummary>>('GET', '/inquiries?size=100'), http<Page<Return>>('GET', '/returns?size=100'), http<any>('GET', '/shipping/today')]);
  const nos = Array.from(new Set([...inq.items.map((x) => x.order_no), ...rets.items.map((x) => x.order_no), ...ship.to_ship.map((x: any) => x.order_no)].filter(Boolean) as string[]));
  const orders = (await Promise.all(nos.map((n) => http<Order>('GET', '/orders/' + encodeURIComponent(n)).catch(() => null)))).filter(Boolean) as Order[];
  const items = orders.map((o) => ({ order_no: o.order_no, status: o.status, customer: o.customer, items_summary: o.items[0]?.product_name + (o.items.length > 1 ? ` 외 ${o.items.length - 1}건` : ''), total_amount: o.total_amount, paid_at: o.paid_at, shipped_at: o.shipped_at, delivered_at: o.delivered_at, relabel_required: o.relabel_required, open_return_count: (o.returns || []).filter((r) => !['completed', 'rejected'].includes(r.status)).length }))
    .filter((o) => !q || o.order_no.includes(q) || o.customer.name.includes(q))
    .sort((a, b) => (b.paid_at || '').localeCompare(a.paid_at || ''));
  return { items, total: items.length, page: 1, size: items.length };
}

// backend 의 status 는 값 하나만 받고 기본이 pending 이다. '' (전체)나 'a,b' 는 상태별로 받아 합친다.
const APPROVAL_STATUSES = ['pending', 'approved', 'rejected', 'stale', 'failed'];
async function listApprovalsReal(status: string): Promise<Page<ApprovalSummary>> {
  const sts = status ? status.split(',') : APPROVAL_STATUSES;
  if (sts.length === 1) return http('GET', '/approvals' + qs({ status: sts[0], size: 100 }));
  const pages = await Promise.all(sts.map((st) => http<Page<ApprovalSummary>>('GET', '/approvals' + qs({ status: st, size: 100 }))));
  const items = pages.flatMap((p) => p.items).sort((a, b) => (a.created_at || '').localeCompare(b.created_at || ''));
  return { items, total: items.length, page: 1, size: items.length };
}

export interface Decision { decision: 'approve' | 'reject'; edits?: Record<string, any>; note?: string; reject_reason?: string; reply_body?: string | null }

export const api = {
  // 1. 인증
  async login(username: string, password: string): Promise<{ token: string; user: User }> {
    const r = MODE === 'real' ? await http<{ token: string; user: User }>('POST', '/auth/login', { username, password }) : await m(() => MOCK.login(username, password));
    localStorage.setItem(TOKEN_KEY, r.token);
    return r;
  },
  me: (): Promise<User> => (MODE === 'real' ? http('GET', '/auth/me') : m(() => { const u = MOCK.me(); if (!u) throw { code: 'UNAUTHORIZED', message: '로그인이 필요합니다.' }; return u; })),
  logout() { localStorage.removeItem(TOKEN_KEY); if (MODE === 'mock') MOCK.logout(); },
  hasToken: () => !!localStorage.getItem(TOKEN_KEY),

  // 2. 문의·고객
  listInquiries: (status?: string): Promise<Page<InquirySummary>> => (MODE === 'real' ? http('GET', '/inquiries' + qs({ status, size: 100 })) : m(() => MOCK.listInquiries(status))),
  getInquiry: (id: number): Promise<InquiryDetail> => (MODE === 'real' ? http('GET', `/inquiries/${id}`) : m(() => { const r = MOCK.getInquiry(id); if (!r) throw { code: 'NOT_FOUND', message: '문의가 없습니다.' }; return r; })),
  reply: (id: number, body: string, set_status: string) => (MODE === 'real' ? http<any>('POST', `/inquiries/${id}/replies`, { body, set_status }) : m(() => { throw { code: 'MOCK', message: '목 모드: 직접 답변은 저장하지 않습니다.' }; })),
  reprocess: (id: number) => (MODE === 'real' ? http('POST', `/inquiries/${id}/reprocess`) : m(() => ({ run: { id: 0, status: 'queued' } }))),
  listCustomers: (): Promise<{ items: Customer[] }> => (MODE === 'real' ? http('GET', '/customers') : m(() => MOCK.listCustomers())),
  createInquiry: (body: { customer_id: number; channel: string; body: string; has_attachment: boolean; attachment_note: string | null; parent_inquiry_id: number | null; auto_process: boolean }) =>
    (MODE === 'real' ? http<any>('POST', '/inquiries', body) : m(() => MOCK.createInquiry(body))),

  // 3. 승인 카드
  listApprovals: (status = 'pending'): Promise<Page<ApprovalSummary>> => (MODE === 'real' ? listApprovalsReal(status) : m(() => MOCK.listApprovals(status))),
  getApproval: (id: number): Promise<Approval> => (MODE === 'real' ? http('GET', `/approvals/${id}`) : m(() => { const a = MOCK.getApproval(id); if (!a) throw { code: 'NOT_FOUND', message: '승인 카드가 없습니다.' }; return a; })),
  decide: (id: number, req: Decision): Promise<any> => (MODE === 'real' ? http('POST', `/approvals/${id}/decision`, req) : m(() => MOCK.decide(id, req))),

  // 4. 주문·반품·상품·알림·감시·대시보드
  listOrders: (q?: string): Promise<Page<any>> => (MODE === 'real' ? composeOrders(q) : m(() => MOCK.listOrders(q))),
  getOrder: (no: string): Promise<Order> => (MODE === 'real' ? http('GET', `/orders/${encodeURIComponent(no)}`) : m(() => { const o = MOCK.getOrder(no); if (!o) throw { code: 'NOT_FOUND', message: '주문이 없습니다.' }; return o; })),
  relabelDone: (no: string) => (MODE === 'real' ? http<any>('POST', `/orders/${encodeURIComponent(no)}/relabel-done`, {}) : m(() => MOCK.relabelDone(no))),
  listReturns: (): Promise<Page<Return>> => (MODE === 'real' ? http('GET', '/returns' + qs({ size: 100 })) : m(() => MOCK.listReturns())),
  pickedUp: (r: Return) => (MODE === 'real' ? http<any>('POST', `/returns/${r.id}/picked-up`, {}) : m(() => MOCK.pickedUp(r.return_no))),
  inspection: (r: Return, result: string, note: string) => (MODE === 'real' ? http<any>('POST', `/returns/${r.id}/inspection`, { result, note }) : m(() => MOCK.inspection(r.return_no, result, note))),
  listProducts: (): Promise<{ items: any[] }> => (MODE === 'real' ? http('GET', '/products') : m(() => MOCK.listProducts())),
  getProduct: (id: number): Promise<any> => (MODE === 'real' ? http('GET', `/products/${id}`) : m(() => { const p = MOCK.getProduct(id); if (!p) throw { code: 'NOT_FOUND', message: '목 데이터에는 이 상품의 상세가 없습니다(상품 15만 있음).' }; return p; })),
  shippingToday: (): Promise<any> => (MODE === 'real' ? http('GET', '/shipping/today') : m(() => MOCK.shippingToday())),
  listNotifications: (): Promise<Page<any>> => (MODE === 'real' ? http('GET', '/notifications' + qs({ size: 100 })) : m(() => MOCK.listNotifications())),
  readNotification: (id: number) => (MODE === 'real' ? http<any>('POST', `/notifications/${id}/read`, {}) : m(() => MOCK.readNotification(id))),
  monitorRun: (): Promise<any> => (MODE === 'real' ? http('POST', '/monitor/run', {}) : m(() => MOCK.monitorRun())),
  dashboard: (): Promise<any> => (MODE === 'real' ? composeDashboard() : m(() => MOCK.dashboard())),

  // 고객 창(로그인 없음, D-048). mock 은 ./mock/customer.ts 의 가짜 응답
  customerList: (): Promise<{ items: any[] }> => (MODE === 'real' ? http('GET', '/customer/customers') : m(() => MC.customers(MOCK.listCustomers().items))),
  customerMode: (): Promise<{ fake_mode: boolean }> => (MODE === 'real' ? http('GET', '/customer/mode') : m(() => ({ fake_mode: true }))),
  customerClock: (now: string | null): Promise<{ now: string; source: string }> => (MODE === 'real' ? http('POST', '/customer/clock', { now }) : m(() => (now ? MOCK.putClock(now) : MOCK.deleteClock()))),
  customerOrders: (cid: number): Promise<{ items: any[] }> => (MODE === 'real' ? http('GET', `/customer/customers/${cid}/orders`) : m(() => MC.orders(cid))),
  compare: (message: string, thinking_budget: number): Promise<{ results: CompareResult[] }> =>
    (MODE === 'real' ? http('POST', '/dev/compare', { message, thinking_budget }) : MP.compare(message, thinking_budget)),
  customerSend: (b: { customer_id: number; body: string; has_attachment: boolean; attachment_note: string | null; demo_at: string | null; order_no?: string | null }): Promise<{ inquiry_id: number; message_id: number }> =>
    (MODE === 'real' ? http('POST', '/customer/messages', b) : m(() => MC.send(b))),
  customerMessages: (cid: number, after: number): Promise<{ items: any[]; inquiry_status: string | null }> =>
    (MODE === 'real' ? http('GET', `/customer/conversations/${cid}/messages?after=${after}`) : m(() => MC.messages(cid, after))),

  // 4-1. 시각 설정(데모)
  getClock: (): Promise<Clock> => (MODE === 'real' ? http('GET', '/clock') : m(() => MOCK.getClock())),
  putClock: (now: string): Promise<Clock> => (MODE === 'real' ? http('PUT', '/clock', { now }) : m(() => MOCK.putClock(now))),
  deleteClock: (): Promise<Clock> => (MODE === 'real' ? http('DELETE', '/clock') : m(() => MOCK.deleteClock())),

  // 4-2. 셀러 비서
  createTurn: (message: string, page_context: PageContext | null, conversation_id: number | null): Promise<TurnCreated> =>
    (MODE === 'real' ? http('POST', '/assistant/turns', { message, page_context, conversation_id }) : m(() => MA.createTurn(message, page_context, conversation_id))),
  turnEvents: (turnId: number, after: number): Promise<TurnEvents> =>
    (MODE === 'real' ? http('GET', `/assistant/turns/${turnId}/events?after=${after}`) : m(() => MA.turnEvents(turnId, after))),

  // 목 전용: 시안 상태 초기화
  resetMock() { (DB as any).resetSt(); },
};
