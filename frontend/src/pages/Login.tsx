import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, MODE } from '../api';
import { useStore } from '../store';

export default function Login() {
  const { setUser } = useStore();
  const nav = useNavigate();
  const [u, setU] = useState('owner');
  const [p, setP] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try { const r = await api.login(u, p); setUser(r.user); nav('/dashboard'); }
    catch (er: any) { setErr(er.code === 'UNAUTHORIZED' ? '아이디 또는 비밀번호가 올바르지 않습니다.' : er.message); }
    finally { setBusy(false); }
  }
  return (
    <div className="login-split">
      <section className="login-hero">
        <div className="row" style={{ gap: 12, position: 'relative', zIndex: 1 }}><span className="logo">새</span><b style={{ fontSize: 22 }}>새벽살림상점</b></div>
        <h1>문의는 에이전트가 처리하고,<br />결정은 대표가 승인합니다</h1>
        <p>배송조회·반품·주소 변경은 바로 처리하고, 환불·약속은 승인 카드로 올라옵니다.</p>
        <div className="hero-mock">
          <div className="p">승인 대기<b>2건</b></div>
          <div className="p chatp"><i>셀러 비서</i><i className="me">승인 대기 요약해줘</i><i>도구 실행 2/2 단계 ✓</i><i>대기 카드 3건이에요.</i></div>
          <div className="p">오늘 자동 답변<b>3건</b></div>
        </div>
        <div className="copy">가상 셀러 데모 · 실제 쇼핑몰과 연결되지 않습니다.</div>
      </section>
      <section className="login-form">
        <div className="login-box">
          <div className="test-acc"><b>시연 계정 · 누르면 자동 선택</b>
            <button type="button" className={u === 'owner' ? 'on' : ''} onClick={() => setU('owner')}><span className="badge b-purple">대표</span>owner · 한서윤<small className="muted">승인 권한</small></button>
            <button type="button" className={u === 'staff' ? 'on' : ''} onClick={() => setU('staff')}><span className="badge b-green">파트타임</span>staff · 민지호<small className="muted">승인 불가</small></button>
          </div>
          <h1>다시 오신 것을 환영합니다</h1>
          <p className="muted" style={{ margin: '0 0 18px' }}>문의 처리 결과와 승인 카드를 확인하세요.</p>
          <form onSubmit={submit}>
            <label className="f" htmlFor="u">아이디</label>
            <select id="u" value={u} onChange={(e) => setU(e.target.value)}>
              <option value="owner">owner — 대표 한서윤 (승인 권한)</option>
              <option value="staff">staff — 파트타임 민지호 (승인 불가)</option>
            </select>
            <label className="f" htmlFor="p">비밀번호</label>
            <input id="p" type="password" value={p} onChange={(e) => setP(e.target.value)} placeholder={MODE === 'mock' ? '목 모드: 아무 값' : '.env 의 SEED_PASSWORD'} />
            {err && <div className="alert crit" style={{ marginTop: 10 }}>{err}</div>}
            <button className="btn primary" disabled={busy} style={{ width: '100%', marginTop: 18, justifyContent: 'center', height: 46, fontSize: 15 }} type="submit">로그인</button>
          </form>
          <p className="hint" style={{ textAlign: 'center', marginTop: 18 }}>API 모드: <b>{MODE}</b> (VITE_API_MODE)</p>
        </div>
      </section>
    </div>
  );
}
