// 데모: 시각 설정(/api/clock). 고객 문의 넣기는 /customer 고객 창으로 옮겼다.
import { useEffect, useState } from 'react';
import { api } from '../api';
import { fmt } from '../lib/format';
import { useLoad, useStore } from '../store';

const PRE: [string, string, string][] = [
  ['SC-05', '2026-12-07T13:40:00+09:00', '월요일 포장 시간대(13~16시) 상품문의'],
  ['SC-02', '2026-12-09T10:20:00+09:00', '수요일 오전 불량 반품 문의'],
  ['SC-02 승인', '2026-12-09T10:35:00+09:00', 'AP-01 승인 → 회수 접수'],
  ['SC-03', '2026-12-09T11:30:00+09:00', '환불 금액 문의 → 13:10 검수 입력'],
  ['SC-03 검수', '2026-12-09T13:10:00+09:00', '반품 화면에서 RT-1204-0005 검수 입력 → AP-03'],
  ['SC-04', '2026-12-09T15:40:00+09:00', '출고 마감(16:00) 20분 전 주소 변경'],
  ['SC-04 라벨', '2026-12-09T15:50:00+09:00', '라벨 교체 완료 → 변경 완료 답변'],
  ['SC-06', '2026-12-09T16:10:00+09:00', '셀러 비서 대화(승인 대기·반품·지연·카드)'],
  ['SC-04 재알림', '2026-12-09T16:30:00+09:00', '라벨 미교체 → "지금 점검" 시 긴급 재알림'],
  ['SC-01', '2026-12-11T22:40:00+09:00', '금요일 밤 영업시간 외 배송조회'],
];

export function ClockPage() {
  const { bump, toast } = useStore();
  const [n, setN] = useState(0);
  const { data: c } = useLoad(() => api.getClock(), [n]);
  const [dt, setDt] = useState('');
  useEffect(() => { const h = window.setInterval(() => setN((x) => x + 1), 5000); return () => window.clearInterval(h); }, []);
  useEffect(() => { if (c && !dt) setDt(c.now.slice(0, 16)); }, [c, dt]);
  async function reset() {
    try {
      const r = await api.deleteClock(); bump(); setDt(''); setN((x) => x + 1);
      toast(r.source === 'env' ? '.env APP_NOW 값으로 돌아갔습니다' : '실제 시각으로 돌아갔습니다');
    } catch (e: any) { toast(e.code + ': ' + e.message); }
  }
  async function put(iso: string) { try { await api.putClock(iso); bump(); toast(fmt(iso) + '로 설정'); } catch (e: any) { toast(e.code + ': ' + e.message); } }
  return (
    <>
      <div className="page-head"><div><h1>데모: 시각 설정</h1><span className="muted">데모에서 "금요일 밤 22:40", "출고 마감 20분 전"을 재현하려고 backend의 현재 시각을 옮깁니다. 설정한 시각부터 시계는 계속 흐릅니다.</span></div></div>
      <div className="grid2">
        <div className="card"><h2>현재 상태</h2>
          {c && <dl className="kv">
            <dt>현재(데모 기준)</dt><dd><b style={{ fontSize: 18 }}>{fmt(c.now, true)}</b></dd>
            <dt>출처</dt><dd><code>{c.source}</code> {c.source === 'api' ? '(PUT으로 설정)' : c.source === 'env' ? '(.env APP_NOW)' : '(실제 시각)'}</dd>
            <dt>실제 시각</dt><dd>{fmt(c.real_now, true)}</dd><dt>차이</dt><dd>{c.offset_sec}초</dd>
            <dt>영업시간</dt><dd>{c.is_business_hours ? <span className="badge b-green">영업시간</span> : <span className="badge b-red">영업시간 외</span>} <small className="muted">평일 10~17시, 점심 12~13시 제외</small></dd>
            <dt>출고 마감</dt><dd>{c.before_shipping_cutoff ? <span className="badge b-blue">마감 전</span> : <span className="badge b-gray">마감 후</span>} <small className="muted">평일 16:00</small></dd>
            <dt>요일</dt><dd>{c.weekday}</dd></dl>}
          <div className="row" style={{ marginTop: 12 }}><button className="btn" onClick={reset}>실제 시각으로 돌아가기</button></div>
        </div>
        <div className="card"><h2>직접 설정</h2>
          <label className="f">시각 (KST)</label><input type="datetime-local" step={60} value={dt} onChange={(e) => setDt(e.target.value)} />
          <div className="row" style={{ marginTop: 10 }}><button className="btn primary" onClick={() => dt && put(dt + ':00+09:00').then(() => setN((x) => x + 1))}>설정</button></div>
          <p className="hint">과거로 돌려도 이미 있는 데이터는 바뀌지 않습니다. LLM 하루 사용량은 실제 날짜 기준입니다.</p>
        </div>
      </div>
      <div className="card"><h2>시나리오 프리셋</h2>
        <table><thead><tr><th>시나리오</th><th>시각</th><th>보여줄 것</th><th /></tr></thead>
          <tbody>{PRE.map((p) => <tr key={p[0]}><td><b>{p[0]}</b></td><td>{fmt(p[1])}</td><td>{p[2]}</td><td><button className="btn sm" onClick={() => put(p[1]).then(() => setN((x) => x + 1))}>이 시각으로</button></td></tr>)}</tbody></table>
      </div>
    </>
  );
}
