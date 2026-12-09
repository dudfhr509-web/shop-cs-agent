// 현황(대시보드) + 알림 + A-03 지금 점검, api-spec 4장
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, PHASE2 } from '../api';
import { ACTOR, Badge, fmt, Icon } from '../lib/format';
import { useLoad, usePageContext, useStore } from '../store';

function Stat({ label, ico, val, sub, to }: { label: string; ico: string; val: number; sub: string; to?: [string, string] }) {
  return <div className="card stat-card"><span className="stat-ico"><Icon n={ico} /></span><div className="muted">{label}</div><div className="stat">{val}</div><div className="hint">{sub}</div>{to && <Link to={to[0]} style={{ fontSize: 12.5, fontWeight: 700 }}>{to[1]} →</Link>}</div>;
}

export default function Dashboard() {
  const { bump } = useStore();
  const { data: d } = useLoad(() => api.dashboard(), []);
  const { data: n } = useLoad(() => api.listNotifications(), []);
  const [mon, setMon] = useState<any>(null);
  usePageContext({ page: 'notifications', label: '현황' });
  if (!d) return <div className="muted">불러오는 중…</div>;
  const by = d.inquiries_by_status;
  const open = by.received + by.processing + by.awaiting_approval + by.needs_human + by.in_progress;
  const total = mon ? mon.results.reduce((s: number, x: any) => s + x.notifications, 0) : 0;

  return (
    <>
      <div className="page-head">
        <div><h1>현황</h1><span className="muted">오늘 처리할 일과 에이전트 상태를 한눈에 봅니다.</span></div>
        <button className="btn" onClick={async () => { setMon(await api.monitorRun()); bump(); }}>A-03 지금 점검</button>
      </div>
      {mon && <div className={'alert ' + (total ? 'warn' : 'info')}>{fmt(mon.ran_at)} 점검 완료 — 규칙 {mon.results.length}개, 새 알림 {total}건. {mon.results.map((x: any) => <span key={x.rule}><code>{x.rule}</code> {x.notifications} · </span>)}
        {!total && <><br /><small>12/09 15:30 이후면 출고 마감 요약, 16:30 이후 라벨 미교체면 긴급 재알림이 생깁니다. <Link to="/clock">데모: 시각 설정</Link>에서 시각을 바꿔 보세요.</small></>}</div>}
      <div className="grid4">
        <Stat label="승인 대기 카드" ico="check" val={d.pending_approvals} sub="되돌리기 어려운 처리" to={['/approvals', '승인 대기 열기']} />
        <Stat label="사람 손이 남은 문의" ico="inbox" val={open} sub={`승인 대기 ${by.awaiting_approval} · 진행 ${by.in_progress} · 사람 ${by.needs_human}`} to={['/inquiries', '문의함 열기']} />
        <Stat label="에이전트가 끝낸 문의" ico="ok" val={by.answered + by.closed} sub={`답변 완료 ${by.answered} · 종료 ${by.closed}`} />
        <Stat label="읽지 않은 알림" ico="bell" val={d.unread_notifications} sub="라벨 교체·검수 대기·재알림" />
      </div>
      <div className="grid2">
        <div className="card">
          <h2>알림 <span className="badge b-red">{n?.unread_count ?? 0}건 안 읽음</span></h2>
          <table><thead><tr><th style={{ width: 70 }}>중요도</th><th>내용</th><th style={{ width: 110 }}>시각</th><th style={{ width: 70 }} /></tr></thead>
            <tbody>{(n?.items || []).map((x: any) => (
              <tr key={x.id} style={{ opacity: x.is_read ? 0.55 : 1 }}>
                <td><Badge map="severity" v={x.severity} /></td>
                <td><b>{x.title}</b><br /><span className="muted">{x.body}</span><br /><small>{ACTOR[x.created_by] || x.created_by} · {x.kind}</small>{' '}
                  {x.return_id ? <Link to="/returns">반품·검수 열기</Link> : x.approval_id ? <Link to={'/approvals?id=' + x.approval_id}>APV-{x.approval_id}</Link> : x.order_no ? <Link to={'/orders/' + x.order_no}>{x.order_no}</Link> : null}</td>
                <td>{fmt(x.created_at)}</td>
                <td>{x.is_read ? <small>읽음</small> : PHASE2 ? <button className="btn sm" onClick={async () => { await api.readNotification(x.id); bump(); }}>읽음</button> : <small className="muted">안 읽음</small>}</td>
              </tr>))}</tbody></table>
        </div>
        <div>
          <div className="card"><h2>진행 중 (사람 손이 남은 일)</h2>
            <table><thead><tr><th>종류</th><th>대상</th><th>상태</th><th>시작</th></tr></thead><tbody>
              {d.in_progress.length ? d.in_progress.map((x: any, i: number) => x.type === 'relabel'
                ? <tr key={i}><td>라벨 교체</td><td><Link to={'/orders/' + x.order_no}>{x.order_no}</Link></td><td><span className="badge b-red">라벨 교체 필요</span></td><td>{fmt(x.since)}</td></tr>
                : <tr key={i}><td>반품</td><td><Link to="/returns">{x.return_no || 'RT #' + x.id}</Link><br /><small>{x.order_no}</small></td><td><Badge map="ret" v={x.status} /></td><td>{fmt(x.since)}</td></tr>)
                : <tr><td colSpan={4} className="muted">없음</td></tr>}
            </tbody></table></div>
          {d.agent && d.llm_usage && <div className="card"><h2>에이전트·LLM</h2><dl className="kv">
            <dt>에이전트 서비스</dt><dd>{d.agent.reachable ? <span className="badge b-green">연결됨</span> : <span className="badge b-red">연결 안 됨</span>} {d.agent.fake_mode ? <span className="badge b-gray">가짜 LLM 모드</span> : <span className="badge b-blue">실제 LLM(:free)</span>}</dd>
            <dt>오늘 LLM 호출</dt><dd>{d.llm_usage.used} / {d.llm_usage.limit}회 <small className="muted">(무료 한도 50회 중 상한 45회)</small></dd>
            <dt>자동 처리</dt><dd>{d.llm_usage.paused ? <span className="badge b-red">오늘 중지됨</span> : <span className="badge b-green">동작 중</span>}</dd>
          </dl></div>}
        </div>
      </div>
    </>
  );
}
