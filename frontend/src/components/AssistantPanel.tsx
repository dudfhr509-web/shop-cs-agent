// 셀러 비서(A-04) 채팅 패널 — api-spec 4-2: POST /assistant/turns → 0.7초 간격 events 폴링
// 대화는 메모리에만 둔다(1차). 버튼은 backend 가 준 actions 만 그린다.
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import { Icon, Markdown } from '../lib/format';
import { useStore } from '../store';
import type { AssistantAction, AssistantEvent, Budget } from '../types';

interface StepView { n: number; total: number; kind: string; tool: string; label: string; status: string; result_summary?: string; error_code?: string }
interface BotMsg { role: 'bot'; turnId: number; steps: StepView[]; total: number; answer?: string; riskBadge?: boolean; actions: AssistantAction[]; approval?: any; error?: { code: string; message: string }; done: boolean; llm?: number; tools?: number }
interface UserMsg { role: 'user'; text: string; at: string; ctx: string | null }
type Msg = BotMsg | UserMsg;

// 시나리오 SC-06 T1~T4 (예시를 누르면 같은 문장을 보낸다)
const EXAMPLES = [
  { text: '오늘 승인 대기 요약해줘', tag: 'T1' },
  { text: '이수아 고객 도마 반품 어디까지 됐어?', tag: 'T2' },
  { text: '지연 배송 있는지 봐줘', tag: 'T3' },
  { text: '이 고객한테 출고 늦어서 죄송하다고, 내일 오전에 출고한다고 답 보내줘', tag: 'T4 · 카드', ap: true, hint: '지연 주문 상세에서' },
];
const PAGE_PATH: Record<string, string> = { inquiries: '/inquiries', approvals: '/approvals', returns: '/returns', products: '/products', notifications: '/dashboard', shipping_today: '/shipping-today', order_detail: '/orders', inquiry_detail: '/inquiries', approval_detail: '/approvals' };
export function actionPath(a: AssistantAction): string {
  switch (a.type) {
    case 'open_approval': return '/approvals?id=' + a.args.approval_id;
    case 'open_order': return '/orders/' + encodeURIComponent(a.args.order_no);
    case 'open_inquiry': return '/inquiries?id=' + a.args.inquiry_id;
    case 'open_return': return '/returns?no=' + encodeURIComponent(a.args.return_no);
    case 'open_product': return '/products?id=' + a.args.product_id;
    case 'open_page': return PAGE_PATH[a.args.page] || '/dashboard';
    default: return '';
  }
}

let memory: { msgs: Msg[]; conversationId: number | null } = { msgs: [], conversationId: null }; // 화면을 옮겨도 이어지게

export default function AssistantPanel({ onClose }: { onClose: () => void }) {
  const { user, pageCtx, bump, toast } = useStore();
  const nav = useNavigate();
  const [msgs, setMsgsState] = useState<Msg[]>(memory.msgs);
  const [text, setText] = useState('');
  const [ctxOff, setCtxOff] = useState(false);
  const [running, setRunning] = useState(false);
  const [budget, setBudget] = useState<Budget | null>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const setMsgs = (f: (m: Msg[]) => Msg[]) => setMsgsState((old) => { const n = f(old); memory.msgs = n; return n; });

  useEffect(() => { const b = bodyRef.current; if (b) b.scrollTop = b.scrollHeight; }, [msgs]);
  // 맥락 끄기는 지금 페이지에만 적용한다. 다른 화면으로 가면 다시 붙는다(SC-06 T2 맥락 없음 → T4 주문 상세 맥락).
  useEffect(() => { setCtxOff(false); }, [pageCtx?.label]);

  function apply(turnId: number, events: AssistantEvent[]) {
    // 보낸 시각은 backend 가상 시계(turn_started.created_at)로 바꿔 적는다. 데모 중 실제 시각과 다르기 때문.
    const started = events.find((e) => e.type === 'turn_started') as any;
    setMsgs((all) => all.map((m, i) => {
      if (started?.created_at && m.role === 'user' && all[i + 1]?.role === 'bot' && (all[i + 1] as BotMsg).turnId === turnId) return { ...m, at: String(started.created_at).slice(11, 16) };
      if (m.role !== 'bot' || m.turnId !== turnId) return m;
      const b: BotMsg = { ...m, steps: [...m.steps] };
      for (const e of events) {
        const d = e.data;
        if (e.type === 'turn_started') setBudget(d.budget);
        else if (e.type === 'step') {
          const i = b.steps.findIndex((s) => s.n === d.n);
          if (i >= 0) b.steps[i] = d; else b.steps.push(d);
          b.total = d.total; // 각 줄의 total 은 가장 최근 이벤트 값으로 다시 그린다
        } else if (e.type === 'approval_created') { b.approval = d; }
        else if (e.type === 'answer') { b.answer = d.text; b.riskBadge = d.risk_badge; }
        else if (e.type === 'actions') b.actions = d.items;
        else if (e.type === 'error') b.error = { code: d.code, message: d.message };
        else if (e.type === 'turn_done') { b.done = true; b.llm = d.llm_calls; b.tools = d.tool_calls; setBudget(d.budget); }
      }
      return b;
    }));
  }

  async function ask(q: string) {
    if (running || !q.trim()) return;
    const cx = ctxOff || !pageCtx ? null : pageCtx;
    const um: UserMsg = { role: 'user', text: q, at: new Date().toTimeString().slice(0, 5), ctx: cx ? cx.label : null };
    setMsgs((m) => [...m, um]);
    setText('');
    setRunning(true);
    try {
      const { label, ...page_context } = cx || ({} as any);
      const t = await api.createTurn(q, cx ? page_context : null, memory.conversationId);
      memory.conversationId = t.conversation_id;
      setMsgs((m) => [...m, { role: 'bot', turnId: t.turn_id, steps: [], total: 0, actions: [], done: false }]);
      let after = 0, done = false, made: false | 'new' | 'existing' = false;
      while (!done) {
        await new Promise((r) => setTimeout(r, 700));
        const r = await api.turnEvents(t.turn_id, after);
        apply(t.turn_id, r.events);
        const ac = r.events.find((e) => e.type === 'approval_created');
        if (ac) made = ac.data?.existing ? 'existing' : 'new';
        after = r.next_after; done = r.done;
      }
      if (made) { bump(); toast(made === 'existing' ? '같은 주문에 대기 중인 카드가 있어 새로 만들지 않았습니다.' : '승인 카드가 준비됐습니다. 승인 대기에서 확인하세요.'); }
    } catch (e: any) {
      setMsgs((m) => [...m, { role: 'bot', turnId: -1, steps: [], total: 0, actions: [], done: true, error: { code: e.code, message: e.message } }]);
    } finally { setRunning(false); }
  }

  const examples = pageCtx?.order_no ? [{ text: '이 주문 요약해줘', tag: '현재 페이지' } as any, ...EXAMPLES] : EXAMPLES;
  const limit = budget?.assistant_limit ?? 12;
  const left = Math.max(0, limit - (budget?.assistant_used ?? 0));

  return (
    <>
      <div className="as-head"><span className="as-ava"><Icon n="spark" /></span>
        <div className="grow"><b>셀러 비서</b> <span className="badge b-purple">A-04</span><small className="muted"><i></i>온라인 · {budget?.fake_mode === false ? '무료 모델' : '가짜 LLM 모드'}</small></div>
        <button title="대화 지우기" onClick={() => { if (!running) { setMsgs(() => []); memory.conversationId = null; } }}><Icon n="reset" /></button>
        <button title="패널 접기" onClick={onClose}><Icon n="x" /></button>
      </div>
      <div className="as-body" ref={bodyRef}>
        <div className="as-row"><span className="as-ava sm"><Icon n="spark" /></span><div className="as-col"><div className="bubble">안녕하세요 {user?.name}님, 셀러 비서예요.<br />승인 대기·반품·배송 상황을 바로 찾아 드리고, 환불·교환·약속처럼 되돌리기 어려운 일은 <b>승인 카드</b>로 만들어 둘게요.</div></div></div>
        {msgs.map((m, i) => m.role === 'user'
          ? <div key={i}><div className="as-row me"><div className="bubble">{m.text}</div></div><div className="me-meta">{m.at}{m.ctx ? ' · @' + m.ctx : ''}</div></div>
          : <Bot key={i} m={m} left={left} limit={limit} onAction={(a) => nav(actionPath(a))} />)}
        <div className="as-suggest"><small className="muted">예시 요청 — 눌러서 보내기</small>
          {examples.map((e) => (
            <button key={e.text} disabled={running} onClick={() => ask(e.text)}><Icon n={e.ap ? 'check' : 'msg'} /><span>{e.text}{e.hint ? <small className="muted"> ({e.hint})</small> : null}</span><span className={'tag' + (e.ap ? ' ap' : '')}>{e.tag}</span></button>
          ))}
        </div>
      </div>
      <div className="as-input">
        <textarea rows={2} value={text} placeholder="셀러 비서에게 시켜 보세요… (Enter 보내기)" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(text); } }} />
        <div className="row">
          <span className={'ctx-chip' + (ctxOff || !pageCtx ? ' off' : '')} title="질문에 자동으로 붙는 맥락(page_context)">@<span>{pageCtx ? '현재 페이지: ' + pageCtx.label : '페이지 맥락 없음'}</span>
            {pageCtx && <button onClick={() => setCtxOff(!ctxOff)} title={ctxOff ? '맥락 다시 붙이기' : '맥락 빼기'}>{ctxOff ? '+' : '×'}</button>}</span>
          <button className="send" disabled={running} onClick={() => ask(text)} title="보내기"><Icon n="send" /></button>
        </div>
      </div>
      <div className="as-foot">오늘 남은 비서 호출 <b>{left}/{limit}</b>{budget?.fake_mode ? ' (가짜 모드는 세지 않음)' : ''} · 금액·환불·약속은 승인 카드에서 확인하세요.</div>
    </>
  );
}

function Bot({ m, left, limit, onAction }: { m: BotMsg; left: number; limit: number; onAction: (a: AssistantAction) => void }) {
  const cur = m.steps[m.steps.length - 1];
  return (
    <div className="as-row"><span className="as-ava sm"><Icon n="spark" /></span><div className="as-col">
      {m.steps.length > 0 && (
        <div className="tools">
          <div className="tools-h"><Icon n="tool" /><span className="grow">{m.done ? '도구 실행 완료' : `도구 실행 중 ${cur.n}/${m.total} 단계 — ${cur.label}`}</span>{m.done && <small className="muted">{m.total} / {m.total} 단계</small>}</div>
          <ol>{m.steps.map((s) => (
            <li key={s.n} className={s.status === 'running' ? 'run' : 'done'}>
              <span className="st">{s.status === 'done' ? <Icon n="ok" /> : s.status === 'error' ? '!' : null}</span>
              <span className="tn">{s.n}/{m.total} {s.label}<code>{s.tool}</code>{s.kind === 'context' && <code>사전 조회 · LLM 아님</code>}</span>
              <span className="ms" />
              <span className={'res' + (s.status === 'running' ? ' muted' : '')}>{s.status === 'running' ? '실행 중…' : s.status === 'error' ? '오류 ' + (s.error_code || '') : s.result_summary || ''}</span>
            </li>))}</ol>
          {m.done && <div className="tools-f">LLM {m.llm || 0}회 · 도구 {m.tools || 0}회 · 남은 비서 호출 {left}/{limit}</div>}
        </div>
      )}
      {!m.done && m.steps.length === 0 && <div className="bubble muted">생각 중…</div>}
      {m.error && <div className="bubble"><span className="badge b-red">{m.error.code}</span> {m.error.message}</div>}
      {m.answer && <div className={'bubble' + (m.approval ? ' approval' : '')}>{m.riskBadge && <span className="badge b-red">위험 문의 포함</span>}<Markdown text={m.answer} /></div>}
      {m.actions.length > 0 && <div className="quick">{m.actions.map((a, i) => <a key={i} href="#" className={i === 0 ? 'main-act' : ''} onClick={(e) => { e.preventDefault(); onAction(a); }}>{a.label}</a>)}</div>}
      {m.approval && <small className="muted">APV-{m.approval.approval_id} {m.approval.existing ? '(기존 대기 카드)' : '새 카드'}</small>}
    </div></div>
  );
}
