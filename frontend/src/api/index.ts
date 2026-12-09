// API 레이어 하나. 화면은 이 파일만 부른다. VITE_API_MODE=mock(기본) | real (아키텍처 11장)
import { http, qs, TOKEN_KEY } from './client';
// @ts-ignore 목 데이터는 JS(시안에서 옮김)
import * as DB from './mock/db.js';
import * as MA from './mock/assistant';
import type {
  Approval, ApprovalSummary, Clock, Customer, Inquiry, InquirySummary, Order, Page, PageContext, Return,
  TurnCreated, TurnEvents, User,
} from '../types';

export const MODE: 'mock' | 'real' = import.meta.env.VITE_API_MODE === 'real' ? 'real' : 'mock';
const MOCK: any = (DB as any).API;

// 목은 동기 함수라 Promise 로 감싸고, 약간 늦춰 실제와 비슷하게 만든다
function m<T>(fn: () => T): Promise<T> {
  return new Promise((ok, fail) => setTimeout(() => { try { ok(fn()); } catch (e) { fail(e); } }, 60));
}

export interface InquiryDetail { inquiry: Inquiry; customer: Customer; order: Order | null; runs: any[]; tool_calls: any[]; messages: any[]; logs: any[]; approvals: ApprovalSummary[]; returns: Return[] }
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
  listApprovals: (status = 'pending'): Promise<Page<ApprovalSummary>> => (MODE === 'real' ? http('GET', '/approvals' + qs({ status, size: 100 })) : m(() => MOCK.listApprovals(status))),
  getApproval: (id: number): Promise<Approval> => (MODE === 'real' ? http('GET', `/approvals/${id}`) : m(() => { const a = MOCK.getApproval(id); if (!a) throw { code: 'NOT_FOUND', message: '승인 카드가 없습니다.' }; return a; })),
  decide: (id: number, req: Decision): Promise<any> => (MODE === 'real' ? http('POST', `/approvals/${id}/decision`, req) : m(() => MOCK.decide(id, req))),

  // 4. 주문·반품·상품·알림·감시·대시보드
  listOrders: (q?: string): Promise<Page<any>> => (MODE === 'real' ? http('GET', '/orders' + qs({ q, size: 100 })) : m(() => MOCK.listOrders(q))),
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
  dashboard: (): Promise<any> => (MODE === 'real' ? http('GET', '/dashboard') : m(() => MOCK.dashboard())),

  // 4-1. 가상 시계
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
