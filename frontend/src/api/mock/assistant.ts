// 셀러 비서(A-04) 목 — api-spec 4-2 의 턴 생성·이벤트 폴링을 흉내 낸다(가짜 LLM 모드, SC-06 T1~T4).
// 턴을 만들 때 이벤트 전체를 미리 계산하고, 시각을 0.5초씩 벌려 두어 폴링하면 순서대로 나오게 한다.
// @ts-ignore 목 데이터는 JS
import * as DB from './db.js';
import type { AssistantAction, AssistantEvent, PageContext, TurnCreated, TurnEvents } from '../../types';

const A: any = (DB as any).API;
const M: any = DB;

// api-spec 4-2 도구 라벨 표
export const TOOL_LABEL: Record<string, string> = {
  get_order: '주문 조회', get_shipment: '배송 조회', get_product: '상품 조회', search_product_faq: 'FAQ 검색',
  get_return_request: '반품 진행 상황 조회', check_return_eligibility: '반품 가능 여부 계산', calc_refund_amount: '환불 예상액 계산',
  create_approval: '승인 카드 초안 만들기(AP-06)', search_orders: '주문 검색', list_pending_approvals: '승인 대기 카드 목록 조회',
  get_approval: '승인 카드 상세 조회', list_delayed_shipments: '지연 배송 목록 조회', list_return_requests: '반품 목록 조회',
  list_inquiries: '문의 목록 조회', get_inquiry: '문의 조회', get_today_summary: '오늘 현황 요약',
};
// 실행 요청 표현(4-2, backend 규칙)
const REQUEST_RE = /처리해|만들어|올려|환불해|교환해|답해|답 해|답 보내|보내줘|보내 줘|안내해|발송해|승인 카드/;
const LIMIT = 12;

interface Step { kind: 'context' | 'tool'; tool: string; label: string; res: string; error?: string }
interface Plan { llm: number; steps: Step[]; text: string; actions: Omit<AssistantAction, 'label'>[]; approval?: { approval_id: number; kind: string; title: string; existing: boolean } }

const lab = (map: string, v: string) => ((M.L[map] || {})[v] || [v])[0];
const wait = (m: number) => { const h = Math.floor(m / 60), mm = m % 60; return h ? `${h}시간 ${mm}분` : `${mm}분`; };

function contextSteps(cx: PageContext | null): Step[] {
  if (!cx) return [];
  if (cx.page === 'order_detail' && cx.order_no) {
    const o = A.getOrder(cx.order_no);
    if (o) return [{ kind: 'context', tool: 'get_order', label: '현재 페이지 확인 — 주문 ' + o.order_no, res: lab('order', o.status) + ' · ' + (o.shipment && o.shipment.status !== 'none' ? o.shipment.tracking_no : '송장 없음') }];
  }
  if (cx.page === 'approval_detail' && cx.approval_id) {
    const a = A.getApproval(cx.approval_id);
    if (a) return [{ kind: 'context', tool: 'get_approval', label: '현재 페이지 확인 — APV-' + a.id, res: a.kind + ' · ' + lab('approval', a.status) }];
  }
  return []; // inquiry_detail 은 1차에서 ID만 전달(사전 조회 없음)
}

function hApprovals(cx: PageContext | null): Plan {
  const items = A.listApprovals('pending').items.slice().sort((a: any, b: any) => b.waiting_minutes - a.waiting_minutes);
  const steps: Step[] = [...contextSteps(cx), { kind: 'context', tool: 'list_pending_approvals', label: TOOL_LABEL.list_pending_approvals, res: items.length + '건' }];
  if (!items.length) return { llm: 1, steps, text: '지금 승인 대기 카드는 **없어요**.', actions: [{ type: 'open_page', args: { page: 'approvals' } }] };
  const top = items[0];
  const full = A.getApproval(top.id);
  const hole = /\[[^\]]{1,10}\]/.test(full.draft_reply);
  steps.push({ kind: 'tool', tool: 'get_approval', label: TOOL_LABEL.get_approval, res: 'APV-' + top.id + (hole ? ' · 초안에 빈칸 있음' : '') });
  const lines = items.map((a: any, i: number) => {
    let extra = '';
    if (i === 0 && a.id === 1) extra = ' — 도마 L **20개** 단체 주문, 15% 할인 희망. 답변 초안의 **단가·합계 칸이 비어 있어** 금액을 넣어야 발송돼요.';
    else if (i === 0 && hole) extra = ' — 답변 초안에 비어 있는 칸이 있어요.';
    return `- **${a.kind} ${a.title}** · ${a.customer.name}${a.origin === 'assistant' ? ' (비서 요청)' : ''}${extra} · **${wait(a.waiting_minutes)}**째 대기`;
  });
  const role = A.me()?.role;
  const acts: Plan['actions'] = [{ type: 'open_approval', args: { approval_id: top.id } }];
  if (top.inquiry_id) acts.push({ type: 'open_inquiry', args: { inquiry_id: top.inquiry_id } });
  return { llm: 2, steps, text: `지금 승인 대기는 **${items.length}건**이에요.\n${lines.join('\n')}${role === 'owner' ? '' : '\n승인은 대표(owner)만 할 수 있어요.'}`, actions: acts };
}

function hReturn(cx: PageContext | null): Plan {
  const no = 'ORD-20261204-0031';
  const o = A.getOrder(no);
  const r = (o.returns || [])[0];
  const ap = A.listApprovals('pending,approved,rejected').items.filter((a: any) => a.order_no === no && a.kind === 'AP-01')[0];
  const steps: Step[] = cx?.order_no === no ? contextSteps(cx) : [{ kind: 'tool', tool: 'search_orders', label: TOOL_LABEL.search_orders, res: '1건: ' + no }];
  steps.push({ kind: 'tool', tool: 'get_return_request', label: TOOL_LABEL.get_return_request, res: r.return_no + ' · ' + lab('ret', r.status) });
  let text: string;
  if (r.status === 'pending_approval') {
    text = `이수아 고객 주문 **${no}**(아카시아 원목 도마 L) 반품은 **대표 승인 대기**예요.\n- 불량 주장(사진 첨부) · 수령 후 2일\n- AP-01 카드가 **${wait(ap?.waiting_minutes || 0)}**째 대기 중 (기본 부담: 판매자)\n- 고객에게는 접수 안내만 나갔어요.`;
  } else if (r.status === 'rejected') {
    text = '이수아 고객 반품은 대표님이 **반려**했어요. 문의 #5는 사람 처리로 넘어갔어요.';
  } else {
    text = `이수아 고객 주문 **${no}** 반품은 **${lab('ret', r.status)}**예요.\n` +
      (r.fee_payer ? `- ${M.REASON[r.reason]} 반품 확정, 반품 배송비 ${M.PAYER[r.fee_payer]} 부담\n` : '') +
      (r.pickup_date ? `- 한빛택배 방문 회수 예정 **${M.fmtDate(r.pickup_date)}**\n` : '') +
      '- 다음 단계: 회수품 도착 → 검수 입력 → 환불 승인 카드(AP-03)가 자동으로 생겨요.';
  }
  const acts: Plan['actions'] = [];
  if (r.status === 'pending_approval' && ap) acts.push({ type: 'open_approval', args: { approval_id: ap.id } });
  acts.push({ type: 'open_return', args: { return_no: r.return_no } });
  acts.push({ type: 'open_order', args: { order_no: no } });
  return { llm: 3, steps, text, actions: acts };
}

function hDelay(cx: PageContext | null): Plan {
  return {
    llm: 1,
    steps: [...contextSteps(cx), { kind: 'context', tool: 'list_delayed_shipments', label: TOOL_LABEL.list_delayed_shipments, res: '2건' }],
    text: '지연 배송은 **2건**이에요.\n1. **미출고** — 문하준 고객 **ORD-20261204-0052**(아카시아 원목 도마 L). 12/04(금) 결제 후 3영업일째 출고되지 않았어요.\n2. **위치 정체** — 배지안 고객 **ORD-20261207-0071**(무광 세라믹 머그 2개). 12/08 09:30 대전HUB 하차 이후 30시간 넘게 이동이 없어요.',
    actions: [{ type: 'open_order', args: { order_no: 'ORD-20261204-0052' } }, { type: 'open_order', args: { order_no: 'ORD-20261207-0071' } }],
  };
}

function hCard(req: string, cx: PageContext | null): Plan {
  if (!cx || cx.page !== 'order_detail' || !cx.order_no) {
    return { llm: 1, steps: [], text: '어느 주문 고객인지 알 수 없어요. 주문 상세 화면에서 다시 말씀해 주세요. (카드는 만들지 않았어요)',
      actions: [{ type: 'open_order', args: { order_no: 'ORD-20261204-0052' } }, { type: 'open_order', args: { order_no: 'ORD-20261207-0071' } }] };
  }
  const o = A.getOrder(cx.order_no);
  const u = A.me();
  const list = M.st().chatApprovals || [];
  const ex = list.find((x: any) => x.order_no === o.order_no && A.getApproval(x.id)?.status === 'pending');
  let id: number;
  if (ex) id = ex.id;
  else {
    id = 100 + list.length + 1;
    const body = `${o.customer.name} 고객님, 주문하신 ${o.items[0].product_name}의 출고가 저희 실수로 늦어졌습니다. 정말 죄송합니다. 12/10(목) 오전에 출고하고 송장번호를 다시 안내드리겠습니다.`;
    list.push({ id, order_no: o.order_no, body, request: req, by_name: u.name, by_role: u.role, created_at: M.nowIso() });
    M.setSt({ chatApprovals: list });
  }
  const a = A.getApproval(id);
  const steps = contextSteps(cx);
  steps.push({ kind: 'tool', tool: 'create_approval', label: TOOL_LABEL.create_approval, res: 'APV-' + id + (ex ? ' 기존 대기 카드' : ' 대기') });
  return {
    llm: 2, steps,
    text: `고객 안내 문구를 **승인 카드(AP-06)**로 만들었습니다. 대표 승인 후 발송됩니다.\n- 약속 항목: **12/10(목) 오전 출고**\n- 주문은 아직 **${lab('order', o.status)}** 상태예요. 출고 처리는 당일 출고 화면에서 해 주세요.` + (u.role === 'owner' ? '' : '\n- 직원 요청으로 표시돼요. 승인은 대표(owner)만 할 수 있어요.'),
    actions: [{ type: 'open_approval', args: { approval_id: id } }, { type: 'open_page', args: { page: 'shipping_today' } }],
    approval: { approval_id: id, kind: 'AP-06', title: a?.title || '출고 지연 사과·출고일 안내', existing: !!ex },
  };
}

function hContext(cx: PageContext | null): Plan | null {
  if (!cx) return null;
  const st0 = contextSteps(cx);
  if (cx.page === 'order_detail' && cx.order_no) {
    const o = A.getOrder(cx.order_no);
    if (!o) return null;
    const steps = [...st0, { kind: 'tool' as const, tool: 'get_return_request', label: TOOL_LABEL.get_return_request, res: (o.returns || []).length ? o.returns.map((r: any) => r.return_no).join(', ') : '반품 없음' }];
    const text = `**${o.order_no}** 요약이에요.\n- ${M.mask(o.customer.name)} · ${o.items.map((i: any) => i.product_name + ' ×' + i.quantity).join(', ')}\n- 상태 **${lab('order', o.status)}** · 결제 ${M.won(o.total_amount)}` +
      ((o.inquiries || []).length ? `\n- 연결 문의 ${o.inquiries.map((q: any) => '#' + q.id).join(', ')}` : '') + (o.relabel_required ? '\n- **라벨 교체 필요** (17:00 집하 전)' : '');
    const acts: Plan['actions'] = [{ type: 'open_order', args: { order_no: o.order_no } }];
    if ((o.inquiries || []).length) acts.push({ type: 'open_inquiry', args: { inquiry_id: o.inquiries[0].id } });
    return { llm: 1, steps, text, actions: acts };
  }
  if (cx.page === 'approval_detail' && cx.approval_id) {
    const a = A.getApproval(cx.approval_id);
    if (a) return { llm: 1, steps: st0, text: `**APV-${a.id} ${a.kind}** ${a.title}\n${a.summary}`, actions: [{ type: 'open_approval', args: { approval_id: a.id } }] };
  }
  return null;
}

// 우선순위(7-10): 카드 요청 표현 > 반품 > 지연 > 승인 대기 > 페이지 맥락
function route(text: string, cx: PageContext | null): Plan {
  const t = text.replace(/\s/g, '');
  if (REQUEST_RE.test(text) && !/승인대기/.test(t)) return hCard(text, cx);
  if (/반품|이수아|도마/.test(t)) return hReturn(cx);
  if (/지연|늦/.test(t)) return hDelay(cx);
  if (/승인|대기/.test(t) && !/이(주문|카드|문의)|현재/.test(t)) return hApprovals(cx);
  return hContext(cx) || { llm: 1, steps: [], text: '이해하지 못했습니다. 셀러 비서는 CS 조회(승인 대기·반품·지연 배송·주문)를 돕고, 바꾸는 일은 승인 카드로 만듭니다.', actions: [] };
}

const PAGE_LABEL: Record<string, string> = { inquiries: '문의함', inquiry_detail: '문의 상세', approvals: '승인 대기 화면', approval_detail: '승인 카드', order_detail: '주문 상세', returns: '반품·검수 화면', products: '상품 화면', notifications: '알림', shipping_today: '당일 출고 화면' };
// backend 버튼 라벨 규칙(4-2 표)
export function actionLabel(a: Omit<AssistantAction, 'label'>): string {
  switch (a.type) {
    case 'open_approval': return `승인 카드 열기 (APV-${a.args.approval_id})`;
    case 'open_order': return `주문 ${a.args.order_no}`;
    case 'open_inquiry': return `문의 #${a.args.inquiry_id}`;
    case 'open_return': return `반품 ${a.args.return_no}`;
    case 'open_product': return '상품 보기';
    case 'open_page': return PAGE_LABEL[a.args.page] || a.args.page;
    default: return String(a.args.chip || '');
  }
}

interface MockTurn { id: number; mode: string; events: (AssistantEvent & { at: number })[] }
const turns: Record<number, MockTurn> = {};
let turnSeq = 0;

export function createTurn(message: string, pageContext: PageContext | null, conversationId: number | null): TurnCreated {
  if (!message.trim() || message.length > 500) throw { code: 'VALIDATION', message: '메시지는 1~500자입니다.' };
  if (Object.values(turns).some((t) => t.events[t.events.length - 1].at > Date.now())) throw { code: 'CONFLICT', message: '진행 중인 비서 요청이 있습니다.' };
  const id = ++turnSeq + Math.floor(Date.now() / 1000) % 100000 * 10;
  const plan = route(message, pageContext);
  const budget = { assistant_used: 0, assistant_limit: LIMIT, my_used: null, my_limit: null, fake_mode: true };
  const ev: Omit<AssistantEvent, 'seq' | 'created_at'>[] = [{ type: 'turn_started', data: { turn_id: id, mode: 'fake', budget } }];
  plan.steps.forEach((s, i) => {
    const n = i + 1, total = n; // 진행 중에는 지금까지 요청된 도구 수 = n
    ev.push({ type: 'step', data: { n, total, kind: s.kind, tool: s.tool, label: s.label, status: 'running' } });
    if (s.tool === 'create_approval' && plan.approval) ev.push({ type: 'approval_created', data: plan.approval });
    ev.push({ type: 'step', data: { n, total, kind: s.kind, tool: s.tool, label: s.label, status: s.error ? 'error' : 'done', result_summary: s.res } });
  });
  ev.push({ type: 'answer', data: { text: plan.text, risk_badge: false, replaced_sentences: 0 } });
  ev.push({ type: 'actions', data: { items: plan.actions.slice(0, 4).map((a) => ({ ...a, label: actionLabel(a) })) } });
  ev.push({ type: 'turn_done', data: { status: 'succeeded', llm_calls: plan.llm, tool_calls: plan.steps.length, budget } });
  const t0 = Date.now();
  turns[id] = { id, mode: 'fake', events: ev.map((e, i) => ({ ...e, seq: i + 1, created_at: M.nowIso(), at: t0 + i * 500 } as any)) };
  return { turn_id: id, conversation_id: conversationId || 1, mode: 'fake', status: 'queued' };
}

export function turnEvents(turnId: number, after: number): TurnEvents {
  const t = turns[turnId];
  if (!t) throw { code: 'NOT_FOUND', message: '턴이 없습니다.' };
  const ready = t.events.filter((e) => e.at <= Date.now());
  const out = ready.filter((e) => e.seq > after).map(({ at, ...e }) => e);
  const done = ready.length === t.events.length;
  return { turn_id: t.id, status: done ? 'succeeded' : 'running', mode: t.mode, done, next_after: ready.length ? ready[ready.length - 1].seq : after, events: out };
}
