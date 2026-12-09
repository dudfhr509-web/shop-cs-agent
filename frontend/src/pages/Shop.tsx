// 고객 사이트(/shop): 관리자와 완전히 분리된 작은 쇼핑몰. 로그인(고객 선택) · 내 주문 · 문의하기.
// 관리자 Layout·비서 패널을 쓰지 않는다. 세션은 localStorage 'shop_customer' 에만 저장(관리자 토큰과 별개).
// 시나리오 문의 빠른 입력·데모 시각은 화면 오른쪽 아래 '데모' 버튼을 눌렀을 때만 펼쳐진다.
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { PRESETS } from './presets';

type Cust = { id: number; customer_code: string; name: string; order_count?: number };
type Order = { order_no: string; items_summary: string; status: string; status_label?: string; tracking_no?: string | null; expected_arrival?: string | null; ordered_at?: string };
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string; order?: Order | null };
type Prefill = { body: string; att: string; at: string } | null;

const KEY = 'shop_customer';
const load = (): Cust | null => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch { return null; } };
const hm = (iso: string) => new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Seoul' });
const ymd = (iso?: string) => (iso ? iso.slice(0, 10).replace(/-/g, '.') : '');
const md = (d: string) => d.slice(5, 10).replace('-', '/');

interface Ctx { me: Cust | null; login: (c: Cust) => void; logout: () => void; prefill: Prefill; setPrefill: (p: Prefill) => void; demoAt: string; setDemoAt: (s: string) => void }
const ShopCtx = createContext<Ctx>(null as any);
const useShop = () => useContext(ShopCtx);

function Demo({ custs }: { custs: Cust[] }) {
  const { login, setPrefill, demoAt, setDemoAt } = useShop();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  function pick(p: (typeof PRESETS)[number]) {
    const c = custs.find((x) => x.customer_code === 'C-' + p.cust);
    if (c) login(c);
    setPrefill({ body: p.body, att: p.att || '', at: p.at }); setDemoAt(p.at); nav('/shop/inquiry'); setOpen(false);
  }
  return (
    <div className="sh-demo">
      {open && <div className="sh-demo-box">
        <b>데모</b><p>시나리오 문의를 문의 작성 칸에 채웁니다. 보내기는 직접 누르세요.</p>
        <div className="sh-sc">{PRESETS.map((p) => <button key={p.sc} onClick={() => pick(p)} title={p.body}><b>{p.sc}</b> {p.label}<small>{p.at.slice(5, 16).replace('T', ' ')}</small></button>)}</div>
        <label>데모 시각(보낼 때 적용, KST)<input type="datetime-local" step={60} value={demoAt.slice(0, 16)} onChange={(e) => setDemoAt(e.target.value ? e.target.value + ':00+09:00' : '')} /></label>
        {demoAt && <a href="#" onClick={(e) => { e.preventDefault(); setDemoAt(''); }}>시각 지정 빼기</a>}
        <a href="/inquiries" target="_blank" rel="noreferrer">관리자 사이트 열기 ↗</a>
      </div>}
      <button className="sh-demo-btn" onClick={() => setOpen(!open)}>데모</button>
    </div>
  );
}

export function ShopLayout() {
  const [me, setMe] = useState<Cust | null>(load);
  const [prefill, setPrefill] = useState<Prefill>(null);
  const [demoAt, setDemoAt] = useState('');
  const [custs, setCusts] = useState<Cust[]>([]);
  const nav = useNavigate();
  useEffect(() => { api.customerList().then((r) => setCusts(r.items)).catch(() => {}); }, []);
  const login = (c: Cust) => { const v = { id: c.id, customer_code: c.customer_code, name: c.name }; localStorage.setItem(KEY, JSON.stringify(v)); setMe(v); };
  const logout = () => { localStorage.removeItem(KEY); setMe(null); nav('/shop/login'); };
  return (
    <ShopCtx.Provider value={{ me, login, logout, prefill, setPrefill, demoAt, setDemoAt }}>
      <div className="sh">
        <header className="sh-head">
          <Link to="/shop/orders" className="sh-brand"><span className="logo">새</span><b>새벽살림상점</b></Link>
          {me && <nav><NavLink to="/shop/orders">내 주문</NavLink><NavLink to="/shop/inquiry">문의하기</NavLink></nav>}
          <span className="grow" />
          {me ? <div className="sh-user"><span className="avatar owner">{me.name[0]}</span>{me.name} 님<a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>로그아웃</a></div> : <NavLink to="/shop/login">로그인</NavLink>}
        </header>
        <main className="sh-main"><Outlet /></main>
        <footer className="sh-foot">새벽살림상점 · 주방·생활 소품 · 고객센터 평일 10~17시</footer>
        <Demo custs={custs} />
      </div>
    </ShopCtx.Provider>
  );
}

export function ShopLogin() {
  const { me, login } = useShop();
  const nav = useNavigate();
  const [custs, setCusts] = useState<Cust[]>([]);
  const [err, setErr] = useState('');
  useEffect(() => { api.customerList().then((r) => setCusts(r.items)).catch((e) => setErr(e.message)); }, []);
  if (me) return <Navigate to="/shop/orders" replace />;
  return (
    <div className="sh-login">
      <h1>로그인</h1>
      <p className="muted">시연용입니다. 비밀번호 없이 고객을 골라 들어갑니다.</p>
      {err && <div className="cw-err">{err}</div>}
      <div className="sh-custs">{custs.map((c) => <button key={c.id} onClick={() => { login(c); nav('/shop/orders'); }}><span className="avatar owner">{c.name[0]}</span><div><b>{c.name}</b><small>{c.customer_code} · 주문 {c.order_count}건</small></div></button>)}</div>
    </div>
  );
}

const STEP: Record<string, number> = { paid: 0, preparing: 1, shipping: 2, delivered: 3 };
function OrderCard({ o, compact }: { o: Order; compact?: boolean }) {
  const n = STEP[o.status];
  return (
    <div className={'sh-order' + (compact ? ' compact' : '')}>
      <div className="sh-order-h"><b>{o.items_summary}</b><span className="sh-badge">{o.status_label || o.status}</span></div>
      <div className="sh-order-m">주문번호 {o.order_no}{o.ordered_at ? ' · ' + ymd(o.ordered_at) : ''}</div>
      {!compact && n !== undefined && <div className="sh-steps">{['결제 완료', '상품 준비', '배송 중', '배송 완료'].map((t, i) => <span key={t} className={i <= n ? 'on' : ''}>{t}</span>)}</div>}
      {(o.tracking_no || o.expected_arrival) && <div className="sh-order-m">{o.tracking_no && <>송장번호 {o.tracking_no}</>}{o.expected_arrival && <> · 도착 예정 {md(o.expected_arrival)}</>}</div>}
    </div>
  );
}

export function ShopOrders() {
  const { me } = useShop();
  const [items, setItems] = useState<Order[] | null>(null);
  const [err, setErr] = useState('');
  useEffect(() => { if (me) api.customerOrders(me.id).then((r) => setItems(r.items)).catch((e) => setErr(e.message)); }, [me]);
  if (!me) return <Navigate to="/shop/login" replace />;
  return (
    <div className="sh-page">
      <h1>내 주문</h1>
      {err && <div className="cw-err">{err}</div>}
      {items && !items.length && <p className="muted">주문 내역이 없습니다.</p>}
      <div className="sh-list">{(items || []).map((o) => <div key={o.order_no} className="sh-card"><OrderCard o={o} /><Link className="btn sm" to={'/shop/inquiry?order=' + encodeURIComponent(o.order_no)}>이 주문 문의하기</Link></div>)}</div>
    </div>
  );
}

export function ShopInquiry() {
  const { me, prefill, setPrefill, demoAt, setDemoAt } = useShop();
  const q = new URLSearchParams(location.search).get('order') || '';
  const [orders, setOrders] = useState<Order[]>([]);
  const [orderNo, setOrderNo] = useState(q);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [body, setBody] = useState('');
  const [att, setAtt] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const last = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const cid = me?.id || 0;

  useEffect(() => { if (cid) api.customerOrders(cid).then((r) => setOrders(r.items)).catch(() => {}); }, [cid]);
  useEffect(() => { if (prefill) { setBody(prefill.body); setAtt(prefill.att); setPrefill(null); } }, [prefill, setPrefill]);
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
  if (!me) return <Navigate to="/shop/login" replace />;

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
  return (
    <div className="sh-page">
      <h1>문의하기</h1>
      <p className="muted">문의를 남기면 담당 에이전트가 바로 확인해 답변드립니다. 보통 몇 분 안에 답변해 드려요.</p>
      <div className="sh-chat">
        <div className="sh-chat-body" ref={box}>
          {!msgs.length && !typing && <p className="cw-empty">아직 문의가 없습니다. 아래에 문의를 작성해 보내 주세요.</p>}
          {msgs.map((m) => m.sent_by === 'customer'
            ? <div key={m.id} className="cw-row me"><time>{hm(m.created_at)}</time><div className="cw-bub me">{m.body}</div></div>
            : <div key={m.id} className="cw-row"><span className="cw-av">새</span><div className="cw-col"><small className="cw-who">{m.sent_by === 'seller' ? '새벽살림상점 담당자' : '새벽살림상점'}</small><div className="cw-bub">{m.body}</div>{m.order && <OrderCard o={m.order} compact />}</div><time>{hm(m.created_at)}</time></div>)}
          {typing && <div className="cw-row"><span className="cw-av">새</span><div className="cw-bub typing">답변 작성 중<i>.</i><i>.</i><i>.</i></div></div>}
        </div>
        {err && <div className="cw-err">{err}</div>}
        <div className="sh-compose">
          <label>관련 주문(선택)
            <select value={orderNo} onChange={(e) => setOrderNo(e.target.value)}><option value="">선택 안 함</option>{orders.map((o) => <option key={o.order_no} value={o.order_no}>{o.order_no} · {o.items_summary}</option>)}</select></label>
          {att && <small className="cw-att">📎 {att} <a href="#" onClick={(e) => { e.preventDefault(); setAtt(''); }}>빼기</a></small>}
          <div className="cw-box">
            <textarea value={body} onChange={(e) => setBody(e.target.value)} placeholder="문의 내용을 입력하세요" rows={3}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
            <button onClick={send} disabled={busy || !body.trim()}>보내기</button>
          </div>
        </div>
      </div>
    </div>
  );
}

