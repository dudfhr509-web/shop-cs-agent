// 고객 창(/customer): 휴대폰 틀 안의 채팅. 로그인·관리자 레이아웃 없음. 고객 선택·시나리오 버튼은 틀 밖 왼쪽 '데모 패널'.
// API: api-spec "고객 창 API"(D-048). 메시지 item 의 order 는 답변 말풍선 아래 주문 카드로 보인다.
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { PRESETS } from './presets';

type Order = { order_no: string; items_summary: string; status: string; status_label?: string; tracking_no?: string | null; expected_arrival?: string | null };
type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string; order?: Order | null };
const hm = (iso: string) => new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Seoul' });
const md = (d: string) => d.slice(5, 10).replace('-', '/');

function OrderCard({ o }: { o: Order }) {
  return (
    <div className="cw-order">
      <div className="cw-order-h"><span>주문 정보</span><b>{o.status_label || o.status}</b></div>
      <div className="cw-order-n">{o.items_summary}</div>
      <dl>
        <dt>주문번호</dt><dd>{o.order_no}</dd>
        {o.tracking_no && <><dt>송장번호</dt><dd>{o.tracking_no}</dd></>}
        {o.expected_arrival && <><dt>도착 예정</dt><dd>{md(o.expected_arrival)}</dd></>}
      </dl>
    </div>
  );
}

export default function Customer() {
  const [custs, setCusts] = useState<any[]>([]);
  const [cid, setCid] = useState(0);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [body, setBody] = useState('');
  const [att, setAtt] = useState('');
  const [demoAt, setDemoAt] = useState<string | null>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [panelOpen, setPanelOpen] = useState(() => window.innerWidth >= 900);
  const last = useRef(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => { api.customerList().then((r) => { setCusts(r.items); if (r.items[0]) setCid(r.items[0].id); }).catch((e) => setErr(e.message)); }, []);
  // 고객을 바꾸면 대화를 처음부터 다시 받는다. 1초 폴링.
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

  function fill(p: (typeof PRESETS)[number]) { const id = custs.find((c) => c.customer_code === 'C-' + p.cust)?.id; if (id) setCid(id); setBody(p.body); setAtt(p.att || ''); setDemoAt(p.at); setErr(''); }
  async function send() {
    const t = body.trim();
    if (!t || !cid || busy) return;
    setBusy(true); setErr('');
    try {
      await api.customerSend({ customer_id: cid, body: t, has_attachment: !!att, attachment_note: att || null, demo_at: demoAt && PRESETS.some((p) => p.body === t) ? demoAt : null });
      setBody(''); setAtt(''); setDemoAt(null);
    } catch (e: any) { setErr((e.code ? e.code + ': ' : '') + e.message); }
    finally { setBusy(false); }
  }
  const typing = status === 'processing' || status === 'received';

  return (
    <div className="cw-stage">
      <aside className={'cw-demo' + (panelOpen ? '' : ' off')}>
        <button className="cw-demo-toggle" onClick={() => setPanelOpen(!panelOpen)} title="데모 패널 열기/닫기">{panelOpen ? '‹' : '데모 ›'}</button>
        {panelOpen && <>
          <h2>데모 패널</h2><p>고객이 휴대폰으로 문의하는 상황을 만듭니다. 이 패널은 시연용이라 고객 화면에는 나오지 않습니다.</p>
          <label>고객 선택
            <select value={cid} onChange={(e) => setCid(Number(e.target.value))}>{custs.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.customer_code})</option>)}</select></label>
          <h3>시나리오 문의 채우기</h3>
          <div className="cw-sc">{PRESETS.map((p) => <button key={p.sc} onClick={() => fill(p)} title={p.body}><b>{p.sc}</b> {p.label}<small>{p.at.slice(5, 16).replace('T', ' ')}</small></button>)}</div>
          <p className="cw-demo-hint">누르면 고객과 문의가 입력창에 채워집니다. 보내기는 휴대폰 안에서 직접 누르세요. 시나리오 원문 그대로 보내면 데모 시각도 함께 맞춰집니다.</p>
          <a href="/inquiries" target="_blank" rel="noreferrer">관리자 화면 열기 ↗</a>
        </>}
      </aside>
      <div className="cw-phone">
        <div className="cw-notch" />
        <header className="cw-head">
          <span className="logo">새</span>
          <div><b>새벽살림상점</b><small>보통 몇 분 안에 답변해 드려요</small></div>
        </header>
        <div className="cw-body" ref={box}>
          <div className="cw-day">문의를 남겨 주세요</div>
          {msgs.map((m) => m.sent_by === 'customer'
            ? <div key={m.id} className="cw-row me"><time>{hm(m.created_at)}</time><div className="cw-bub me">{m.body}</div></div>
            : <div key={m.id} className="cw-row"><span className="cw-av">새</span><div className="cw-col"><div className="cw-bub">{m.body}</div>{m.order && <OrderCard o={m.order} />}</div><time>{hm(m.created_at)}</time></div>)}
          {typing && <div className="cw-row"><span className="cw-av">새</span><div className="cw-bub typing">입력 중<i>.</i><i>.</i><i>.</i></div></div>}
        </div>
        {err && <div className="cw-err">{err}</div>}
        <div className="cw-input">
          {att && <small className="cw-att">📎 {att} <a href="#" onClick={(e) => { e.preventDefault(); setAtt(''); }}>빼기</a></small>}
          <div className="cw-box">
            <textarea value={body} onChange={(e) => setBody(e.target.value)} placeholder="메시지를 입력하세요" rows={2}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
            <button onClick={send} disabled={busy || !body.trim()} aria-label="보내기">↑</button>
          </div>
        </div>
      </div>
    </div>
  );
}
