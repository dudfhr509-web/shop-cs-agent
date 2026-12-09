// 고객 창(/customer): 로그인 없는 톡톡 느낌 채팅. 관리자 레이아웃·비서 패널 없음. API: api-spec "고객 창 API"(D-048)
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { PRESETS } from './presets';

type Msg = { id: number; inquiry_id: number; sent_by: string; body: string; created_at: string };
const WHO: Record<string, string> = { agent: '새벽살림상점', executor: '새벽살림상점', seller: '새벽살림상점 담당자' };
const hm = (iso: string) => { const d = new Date(iso); return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Seoul' }); };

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

  const codeToId = (code: number) => custs.find((c) => c.customer_code === 'C-' + code)?.id;
  function fill(p: (typeof PRESETS)[number]) { const id = codeToId(p.cust); if (id) setCid(id); setBody(p.body); setAtt(p.att || ''); setDemoAt(p.at); setErr(''); }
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
  const cur = custs.find((c) => c.id === cid);
  const typing = status === 'processing' || status === 'received';

  return (
    <div className="cw">
      <header className="cw-head">
        <div><b>새벽살림상점</b><small>문의하기 · 보통 몇 분 안에 답변드려요</small></div>
        <label className="cw-who">고객 선택(시연용)
          <select value={cid} onChange={(e) => setCid(Number(e.target.value))}>{custs.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.customer_code})</option>)}</select></label>
      </header>
      <div className="cw-presets"><span>시나리오 문의 채우기</span>
        {PRESETS.map((p) => <button key={p.sc} title={p.body} onClick={() => fill(p)}>{p.sc} {p.label}</button>)}</div>
      <div className="cw-body" ref={box}>
        {!msgs.length && <p className="cw-empty">{cur ? `${cur.name}님으로 문의합니다. 아래에 입력하거나 위 버튼으로 문의 내용을 채우세요.` : ''}</p>}
        {msgs.map((m) => m.sent_by === 'customer'
          ? <div key={m.id} className="cw-row me"><time>{hm(m.created_at)}</time><div className="cw-bub me">{m.body}</div></div>
          : <div key={m.id} className="cw-row"><span className="cw-av">새</span><div><small>{WHO[m.sent_by] || '새벽살림상점'}</small><div className="cw-bub">{m.body}</div></div><time>{hm(m.created_at)}</time></div>)}
        {typing && <div className="cw-row"><span className="cw-av">새</span><div className="cw-bub typing">답변 작성 중<i>.</i><i>.</i><i>.</i></div></div>}
      </div>
      {err && <div className="cw-err">{err}</div>}
      <div className="cw-input">
        {att && <small className="cw-att">📎 첨부 사진: {att} <a href="#" onClick={(e) => { e.preventDefault(); setAtt(''); }}>빼기</a></small>}
        <div className="cw-box">
          <textarea value={body} onChange={(e) => setBody(e.target.value)} placeholder="문의 내용을 입력하세요" rows={3}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
          <button onClick={send} disabled={busy || !body.trim()}>보내기</button>
        </div>
      </div>
    </div>
  );
}
