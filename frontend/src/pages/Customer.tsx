// 고객센터(/customer): 관리자와 완전히 분리된 고객용 한 화면. 로그인(시나리오 고객 선택, 비밀번호 없음) 후
// 왼쪽 = 내 주문 목록('이 주문 문의' 버튼), 오른쪽 = 문의 채팅(답변 아래 주문 카드, '답변 작성 중').
// 세션은 localStorage 'customer_session' 에만 저장(관리자 토큰과 별개). 시나리오 빠른 입력·데모 시각은 위쪽 '데모' 영역(접힘).
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { PRESETS } from './presets';

const SC06_AT = '2026-12-09T16:10:00+09:00';

type Cust = { id: number; customer_code: string; name: string; order_count?: number };
type Order = { order_no: string; items_summary: string; status: string; status_label?: string; tracking_no?: string | null; expected_arrival?: string | null; ordered_at?: string };
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string; order?: Order | null };

const KEY = 'customer_session';
const load = (): Cust | null => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch { return null; } };
const hm = (iso: string) => new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Seoul' });
const ymd = (iso?: string) => (iso ? iso.slice(0, 10).replace(/-/g, '.') : '');
const md = (d: string) => d.slice(5, 10).replace('-', '/');
const STEP: Record<string, number> = { paid: 0, preparing: 1, packed: 1, shipped: 2, shipping: 2, delivered: 3 }; // cancelled 등은 스테퍼 없이 배지만

const LABELS = ['결제 완료', '상품 준비', '배송 중', '배송 완료'];
// 진행 단계 표시(클릭 불가): 지난 단계 = 체크, 현재 = 채움, 이후 = 회색. 알 수 없는 status 는 그리지 않고 배지 라벨만 보인다.
function Stepper({ n }: { n: number }) {
  return (
    <ol className="sh-stepper" aria-label="주문 진행 단계">
      {LABELS.map((t, i) => (
        <li key={t} className={i < n ? 'done' : i === n ? 'cur' : ''} aria-current={i === n ? 'step' : undefined}>
          <i>{i < n ? '✓' : ''}</i><span>{t}</span>
        </li>
      ))}
    </ol>
  );
}

function OrderCard({ o, compact, picked, onPick }: { o: Order; compact?: boolean; picked?: boolean; onPick?: () => void }) {
  const n = STEP[o.status];
  return (
    <div className={'sh-order' + (compact ? ' compact' : '') + (picked ? ' picked' : '')}>
      <div className="sh-order-h"><b>{o.items_summary}</b><span className="sh-badge">{o.status_label || o.status}</span></div>
      <div className="sh-order-m">주문번호 {o.order_no}{o.ordered_at ? ' · ' + ymd(o.ordered_at) : ''}</div>
      {n !== undefined && <Stepper n={n} />}
      {(o.tracking_no || o.expected_arrival) && <div className="sh-order-m">{o.tracking_no && <>송장 {o.tracking_no}</>}{o.expected_arrival && <> · 도착 예정 {md(o.expected_arrival)}</>}</div>}
      {onPick && <button className={'btn sm' + (picked ? ' primary' : '')} onClick={onPick}>{picked ? '문의 대상 ✓' : '이 주문 문의'}</button>}
    </div>
  );
}

export default function Customer() {
  const [me, setMe] = useState<Cust | null>(load);
  const [custs, setCusts] = useState<Cust[]>([]);
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [orderNo, setOrderNo] = useState('');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [body, setBody] = useState('');
  const [att, setAtt] = useState('');
  const [demoAt, setDemoAt] = useState('');
  const [demoOpen, setDemoOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const last = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const cid = me?.id || 0;

  const [fake, setFake] = useState(false);
  useEffect(() => { api.customerMode().then((r) => setFake(r.fake_mode)).catch(() => {}); }, []);
  useEffect(() => { api.customerList().then((r) => setCusts(r.items)).catch((e) => setErr(e.message)); }, []);
  const login = (c: Cust) => { const v = { id: c.id, customer_code: c.customer_code, name: c.name }; localStorage.setItem(KEY, JSON.stringify(v)); setMe(v); setOrderNo(''); setErr(''); };
  const logout = () => { localStorage.removeItem(KEY); setMe(null); setOrders(null); setMsgs([]); };
  useEffect(() => { if (cid) { setOrders(null); api.customerOrders(cid).then((r) => setOrders(r.items)).catch((e) => setErr(e.message)); } }, [cid]);
  useEffect(() => {
    if (!cid) return;
    setMsgs([]); setStatus(null); last.current = 0;
    let alive = true;
    const tick = async () => {
      try {
        const r = await api.customerMessages(cid, last.current);
        if (!alive) return;
        if (r.items.length) { last.current = Math.max(...r.items.map((x: Msg) => x.id)); setMsgs((p) => [...p, ...r.items.filter((x: Msg) => !p.some((y) => y.id === x.id))]); }
        setStatus(r.inquiry_status);
      } catch (e: any) { if (alive) setErr(e.message); }
    };
    tick(); const h = window.setInterval(tick, 1000);
    return () => { alive = false; window.clearInterval(h); };
  }, [cid]);
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }); }, [msgs, status]);

  const [clockNote, setClockNote] = useState('');
  async function setClock(now: string | null) {
    try {
      const r = await api.customerClock(now);
      setClockNote((r.source === 'real' ? '실제 시각 ' : '데모 시각 ') + md(r.now) + ' ' + hm(r.now));
    } catch (e: any) { setErr((e.code ? e.code + ': ' : '') + e.message); }
  }
  function preset(p: (typeof PRESETS)[number]) {
    setClock(p.at);
    const c = custs.find((x) => x.customer_code === 'C-' + p.cust);
    if (c && c.id !== cid) login(c);
    setBody(p.body); setAtt(p.att || ''); setDemoAt(p.at); setErr('');
  }
  async function send() {
    const t = body.trim();
    if (!t || busy) return;
    setBusy(true); setErr('');
    try {
      await api.customerSend({ customer_id: cid, body: t, has_attachment: !!att, attachment_note: att || null, demo_at: demoAt || null, order_no: orderNo || null });
      setBody(''); setAtt(''); setDemoAt('');
    } catch (e: any) { setErr((e.code ? e.code + ': ' : '') + e.message); }
    finally { setBusy(false); }
  }
  const typing = status === 'processing' || status === 'received';
  const picked = (orders || []).find((o) => o.order_no === orderNo);

  return (
    <div className="sh">
      <header className="sh-head">
        <div className="sh-brand"><span className="logo">새</span><b>새벽살림상점 고객센터</b></div>
        <span className="grow" />
        <button className={'sh-demo-btn' + (demoOpen ? ' on' : '')} onClick={() => setDemoOpen(!demoOpen)}>데모 {demoOpen ? '▴' : '▾'}</button>
        {me && <div className="sh-user"><span className="avatar owner">{me.name[0]}</span>{me.name} 님<a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>로그아웃</a></div>}
      </header>
      {demoOpen && <div className="sh-demobar">
        {fake && <div className="sh-demonote">가짜 LLM 모드에서는 시나리오 문장(아래 버튼)만 처리됩니다. 다른 문장은 사람 확인으로 넘어가요.</div>}
        <span>시나리오 문의 채우기</span>
        {PRESETS.map((p) => <button key={p.sc} onClick={() => preset(p)} title={p.body}><b>{p.sc}</b> {p.label}</button>)}
        <button onClick={() => { setDemoAt(''); setClock(SC06_AT); }} title="문의 없이 시각만 맞춥니다. 대화는 관리자 사이트의 셀러 비서에서"><b>SC-06</b> 셀러 비서(시각만)</button>
        <button onClick={() => { setDemoAt(''); setClock(null); }}>실제 시각으로 돌아가기</button>
        {clockNote && <span role="status">{clockNote}</span>}
        <label>데모 시각(보낼 때 적용)<input type="datetime-local" step={60} value={demoAt.slice(0, 16)} onChange={(e) => setDemoAt(e.target.value ? e.target.value + ':00+09:00' : '')} /></label>
        <a href="/admin/inquiries" target="_blank" rel="noreferrer">관리자 사이트 ↗</a>
      </div>}
      {!me ? (
        <main className="sh-main"><div className="sh-login">
          <h1>로그인</h1><p className="muted">시연용입니다. 비밀번호 없이 고객을 골라 들어갑니다.</p>
          {err && <div className="cw-err">{err}</div>}
          <div className="sh-custs">{custs.map((c) => <button key={c.id} onClick={() => login(c)}><span className="avatar owner">{c.name[0]}</span><div><b>{c.name}</b><small>{c.customer_code} · 주문 {c.order_count}건</small></div></button>)}</div>
        </div></main>
      ) : (
        <main className="sh-main wide"><div className="sh-desk">
          <section className="sh-left">
            <h2>내 주문</h2>
            {orders === null && <p className="muted">불러오는 중…</p>}
            {orders && !orders.length && <p className="muted">주문 내역이 없습니다.</p>}
            <div className="sh-list">{(orders || []).map((o) => <OrderCard key={o.order_no} o={o} picked={o.order_no === orderNo} onPick={() => setOrderNo(o.order_no === orderNo ? '' : o.order_no)} />)}</div>
          </section>
          <section className="sh-right">
            <h2>문의 채팅 <small className="muted">보통 몇 분 안에 답변해 드려요</small></h2>
            <div className="sh-chat">
              <div className="sh-chat-body" ref={box}>
                {!msgs.length && !typing && <p className="cw-empty">아직 문의가 없습니다. 왼쪽에서 주문을 고르고 문의를 남겨 보세요.</p>}
                {msgs.map((m) => m.sent_by === 'customer'
                  ? <div key={m.id} className="cw-row me"><time>{hm(m.created_at)}</time><div className="cw-bub me">{m.body}</div></div>
                  : <div key={m.id} className="cw-row"><span className="cw-av">새</span><div className="cw-col"><small className="cw-who">{m.sent_by === 'seller' ? '새벽살림상점 담당자' : '새벽살림상점'}</small><div className="cw-bub">{m.body}</div>{m.order && <OrderCard o={m.order} compact />}</div><time>{hm(m.created_at)}</time></div>)}
                {typing && <div className="cw-row"><span className="cw-av">새</span><div className="cw-bub typing">답변 작성 중<i>.</i><i>.</i><i>.</i></div></div>}
              </div>
              {err && <div className="cw-err">{err}</div>}
              <div className="sh-compose">
                <div className="sh-target">문의 대상: {picked ? <><b>{picked.items_summary}</b> ({picked.order_no}) <a href="#" onClick={(e) => { e.preventDefault(); setOrderNo(''); }}>해제</a></> : <span className="muted">선택 안 함 (왼쪽에서 주문을 고를 수 있어요)</span>}</div>
                {att && <small className="cw-att">📎 {att} <a href="#" onClick={(e) => { e.preventDefault(); setAtt(''); }}>빼기</a></small>}
                <div className="cw-box">
                  <textarea value={body} onChange={(e) => setBody(e.target.value)} placeholder="문의 내용을 입력하세요" rows={3}
                    onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
                  <button onClick={send} disabled={busy || !body.trim()}>보내기</button>
                </div>
              </div>
            </div>
          </section>
        </div></main>
      )}
    </div>
  );
}
