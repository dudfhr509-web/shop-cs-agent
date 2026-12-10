// 시안 D-033 레이아웃: 상단 바 + 아이콘 레일 + 메뉴 패널 + 본문 + 셀러 비서 패널
import { useEffect, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, MODE } from '../api';
import { fmt, Icon } from '../lib/format';
import { useLoad, useStore } from '../store';
import AssistantPanel from './AssistantPanel';
import type { Clock } from '../types';

type Item = [path: string, label: string, icon: string, count?: 'inq' | 'apv' | 'ship'];
const GROUPS: { key: string; label: string; icon: string; title: string; desc: string; items: Item[] }[] = [
  { key: 'home', label: '현황', icon: 'home', title: '현황', desc: '오늘 처리할 일 · 알림', items: [['/dashboard', '현황', 'home']] },
  { key: 'cs', label: 'CS', icon: 'inbox', title: 'CS 처리', desc: '문의 · 에이전트 결과 · 승인', items: [['/inquiries', '문의함', 'inbox', 'inq'], ['/approvals', '승인 대기', 'check', 'apv']] },
  { key: 'order', label: '주문', icon: 'box', title: '주문·출고', desc: '주문 · 당일 출고 · 반품', items: [['/orders', '주문 조회', 'list'], ['/shipping-today', '당일 출고', 'truck', 'ship'], ['/returns', '반품·검수', 'undo'], ['/products', '상품 상세', 'tag']] },
  { key: 'demo', label: '데모', icon: 'flask', title: '데모 도구', desc: '시연용 시각 설정', items: [['/clock', '데모: 시각 설정', 'clock']] },
];
const UI_KEY = 'shopcs_ui';
function loadUi(): { menuOff?: boolean; asstOff?: boolean } { try { return JSON.parse(localStorage.getItem(UI_KEY) || '{}'); } catch { return {}; } }

export default function Layout({ children }: { children: ReactNode }) {
  const { user, setUser, toastMsg, tick } = useStore();
  const loc = useLocation();
  const nav = useNavigate();
  const [ui, setUiState] = useState(loadUi);
  const setUi = (p: typeof ui) => { const n = { ...ui, ...p }; setUiState(n); localStorage.setItem(UI_KEY, JSON.stringify(n)); };
  // 저장된 선택이 없으면 폭으로: 1500px 미만은 메뉴 패널, 1200px 미만은 비서 패널을 접은 채 시작
  const menuOff = ui.menuOff ?? window.innerWidth < 1500;
  const asstOff = ui.asstOff ?? window.innerWidth < 1200;

  const { data: dash } = useLoad(() => api.dashboard(), []);
  const { data: ship } = useLoad(() => api.shippingToday(), []);
  const [clock, setClock] = useState<Clock | null>(null);
  useEffect(() => {
    const f = () => api.getClock().then(setClock).catch(() => {});
    f(); const h = window.setInterval(f, 15000); return () => window.clearInterval(h);
  }, [tick]);

  const counts = {
    inq: dash ? ['received', 'awaiting_approval', 'needs_human'].reduce((n, k) => n + (dash.inquiries_by_status[k] || 0), 0) : 0,
    apv: dash?.pending_approvals || 0,
    ship: ship ? ship.to_ship.filter((x: any) => x.relabel_required).length : 0,
  };
  let grp = GROUPS[0], item = GROUPS[0].items[0];
  GROUPS.forEach((g) => g.items.forEach((it) => { if (loc.pathname.startsWith(it[0])) { grp = g; item = it; } }));
  if (!user) return null;
  const usage = dash?.llm_usage; // real 1차에는 없음(GET /api/llm-usage 는 2차)
  const pct = usage ? Math.round((usage.used / usage.limit) * 100) : 0;
  const logout = () => { api.logout(); setUser(null); nav('/login'); };
  const reset = () => { const keep = user; api.resetMock(); api.login(keep.username, 'mock').then(() => location.reload()); };

  return (
    <>
      <header className="topbar">
        <div className="tb-brand"><span className="logo">새</span><b>새벽살림상점</b><span className="chip-draft">{MODE === 'mock' ? '목 데이터' : 'CS'}</span></div>
        <div className="tb-crumb">{grp.title} / <b>{item[1]}</b></div>
        <label className="tb-search"><Icon n="search" />
          <input placeholder="주문번호, 고객명으로 주문 찾기" onKeyDown={(e) => { if (e.key === 'Enter') nav('/orders?q=' + encodeURIComponent((e.target as HTMLInputElement).value.trim())); }} />
          <kbd>Enter</kbd></label>
        <div className="tb-clock"><b>{clock ? fmt(clock.now) : ''}{clock && clock.source !== 'real' && <span className="badge b-purple tb-demo" title="시나리오 재현용으로 바꿔 둔 시각입니다">데모 시각</span>}</b>
          {clock && <span className="row">
            {clock.is_business_hours ? <span className="badge b-green">영업시간</span> : <span className="badge b-red">영업시간 외</span>}
            {clock.before_shipping_cutoff ? <span className="badge b-blue">출고 마감 전</span> : <span className="badge b-gray">출고 마감 후</span>}
          </span>}</div>
        <Link className="tb-icon" to="/clock" title="데모: 시각 설정"><Icon n="clock" /></Link>
        <Link className="tb-icon" to="/dashboard" title={`알림 ${dash?.unread_notifications || 0}건 안 읽음`}><Icon n="bell" />{dash?.unread_notifications ? <span className="dot" /> : null}</Link>
        <button className={'tb-asst' + (asstOff ? '' : ' on')} onClick={() => setUi({ asstOff: !asstOff })} title="셀러 비서 패널 열기/닫기"><Icon n="spark" />셀러 비서</button>
        <div className="tb-user"><span className={'avatar ' + user.role}>{user.name[0]}</span><div><b>{user.name}</b><small>{user.role === 'owner' ? '대표 · 승인 권한' : '파트타임 · 승인 불가'}</small></div></div>
      </header>
      <div className={'shell' + (menuOff ? ' menu-off' : '') + (asstOff ? ' asst-off' : '')}>
        <nav className="rail">
          {GROUPS.map((g) => {
            const c = g.items.reduce((n, it) => n + (it[3] ? counts[it[3]] : 0), 0);
            return <Link key={g.key} to={g.items[0][0]} className={g === grp ? 'on' : ''} title={g.title}><Icon n={g.icon} />{g.label}{c ? <span className="cnt">{c}</span> : null}</Link>;
          })}
          <span className="grow" />
          <button className="expand" onClick={() => setUi({ menuOff: false })} title="메뉴 펼치기"><Icon n="right" /></button>
          <a href="#" onClick={(e) => { e.preventDefault(); logout(); }} title="로그아웃"><Icon n="logout" />로그아웃</a>
        </nav>
        <aside className="menu-panel">
          <div className="mp-head"><h2>{grp.title}</h2><small>{grp.desc}</small></div>
          <div className="mp-nav">{grp.items.map((it) => (
            <Link key={it[0]} to={it[0]} className={it === item ? 'on' : ''}><Icon n={it[2]} /><span>{it[1]}</span>{it[3] && counts[it[3]] ? <span className="cnt">{counts[it[3]]}</span> : null}</Link>
          ))}</div>
          <div className="mp-foot">
            {usage ? <div className="mp-card"><div className="row" style={{ justifyContent: 'space-between' }}><b>LLM 사용량(오늘)</b><span>{pct}%</span></div><div className="bar"><i style={{ width: pct + '%' }} /></div>
              <small style={{ color: '#a9acd0' }}>{usage.used} / {usage.limit}회 · 무료 모델{dash?.agent?.fake_mode ? ' · 가짜 LLM 모드' : ''}</small></div>
              : <div className="mp-card"><b>실제 API 모드</b><small style={{ color: '#a9acd0', display: 'block', marginTop: 4 }}>backend :8000 · LLM 사용량 화면은 2차</small></div>}
            {MODE === 'mock' && <div className="mp-card"><b>목 데이터 모드</b><small style={{ color: '#a9acd0', display: 'block', margin: '4px 0 8px' }}>클릭 결과는 이 브라우저에만 저장됩니다.</small><button onClick={reset}>데모 초기화</button></div>}
            <div className="mp-card mp-user"><span className={'avatar ' + user.role}>{user.name[0]}</span><div className="grow"><b>{user.name}</b><br /><small>{user.role === 'owner' ? '대표' : '파트타임'} · {user.username}</small></div></div>
            <button className="mp-collapse" onClick={() => setUi({ menuOff: true })} title="메뉴 접기"><Icon n="left" /></button>
          </div>
        </aside>
        <main className="main"><div className="content">{children}</div></main>
        <aside className="assistant"><AssistantPanel onClose={() => setUi({ asstOff: true })} /></aside>
      </div>
      {toastMsg && <div className="toast" style={{ display: 'block' }}>{toastMsg}</div>}
    </>
  );
}
