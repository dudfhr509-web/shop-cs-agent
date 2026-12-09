// 데모 도구: 가상 고객 문의 넣기(POST /api/inquiries) · 가상 시계(/api/clock)
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, MODE, PHASE2 } from '../api';
import { Badge, fmt } from '../lib/format';
import { useLoad, useStore } from '../store';
import { PRESETS } from './presets';

export function Simulator() {
  const { bump, toast } = useStore();
  const nav = useNavigate();
  const { data: customers } = useLoad(() => api.listCustomers(), []);
  const [cur, setCur] = useState<(typeof PRESETS)[number] | null>(null);
  const [cust, setCust] = useState(0);
  const [ch, setCh] = useState('talktalk');
  const [body, setBody] = useState('');
  const [att, setAtt] = useState(false);
  const [attNote, setAttNote] = useState('');
  const [auto, setAuto] = useState(true);
  const [out, setOut] = useState<any>(null);
  useEffect(() => { if (!cust && customers?.items.length) setCust(customers.items[0].id); }, [customers, cust]);

  // 프리셋 고객은 고객 코드(C-101 …)로 찾는다. 목 id(101)와 실제 시드 id(1)가 달라서.
  const custIdOf = (p: (typeof PRESETS)[number]) => (customers?.items || []).find((c) => c.customer_code === 'C-' + p.cust)?.id ?? p.cust;
  function choose(p: (typeof PRESETS)[number]) { setCur(p); setCust(custIdOf(p)); setCh(p.ch); setBody(p.body); setAtt(!!p.att); setAttNote(p.att || ''); }
  async function send() {
    if (!body.trim()) { toast('문의 원문을 입력하세요 (422 VALIDATION)'); return; }
    try {
      // 프리셋을 고른 그대로 보내면 시계를 프리셋 시각으로 먼저 맞춘다(1차-범위 6-1 #2)
      if (cur && body.trim() === cur.body) { await api.putClock(cur.at); }
      const r = await api.createInquiry({ customer_id: cust, channel: ch, body: body.trim(), has_attachment: att, attachment_note: att ? attNote : null, parent_inquiry_id: null, auto_process: auto });
      setOut(r); bump();
    } catch (e: any) { toast(e.code + ': ' + e.message); }
  }
  return (
    <>
      <div className="page-head"><div><h1>가상 고객 문의 넣기</h1><span className="muted">데모용 시뮬레이터. 고객이 톡톡·Q&amp;A로 문의를 보낸 것처럼 등록하면 에이전트(A-01)가 바로 처리합니다.</span></div></div>
      <div className="grid2">
        <div className="card"><h2>시나리오 프리셋</h2>
          <p className="hint" style={{ marginTop: 0 }}>누르면 고객·채널·원문이 채워집니다. 그대로 등록하면 시계를 그 시나리오 접수 시각으로 먼저 맞춥니다.</p>
          <div className="stack">{PRESETS.map((p) => (
            <div key={p.sc} className="row" style={{ justifyContent: 'space-between', border: '1px solid #e5e7eb', borderRadius: 6, padding: '8px 10px' }}>
              <span><b>{p.sc}</b> {p.label}<br /><small className="muted">접수 {fmt(p.at)}</small></span>
              <button className="btn sm" onClick={() => choose(p)}>채우기</button>
            </div>))}</div>
        </div>
        <div className="card"><h2>문의 내용</h2>
          <label className="f">고객</label>
          <select value={cust} onChange={(e) => setCust(Number(e.target.value))}>{(customers?.items || []).map((c) => <option key={c.id} value={c.id}>{c.customer_code} {c.name}{c.talktalk_id ? ' · 톡톡' : ''}{c.store_account_id ? ' · 스토어' : ''}</option>)}</select>
          <label className="f">채널</label>
          <select value={ch} onChange={(e) => setCh(e.target.value)}><option value="talktalk">네이버 톡톡</option><option value="qna">Q&amp;A·판매자센터</option><option value="phone">전화(메모)</option></select>
          <label className="f">문의 원문</label><textarea value={body} onChange={(e) => setBody(e.target.value)} style={{ minHeight: 120 }} />
          <div className="row" style={{ marginTop: 8 }}><label><input type="checkbox" checked={att} onChange={(e) => setAtt(e.target.checked)} /> 사진 첨부</label><input type="text" value={attNote} onChange={(e) => setAttNote(e.target.value)} placeholder="첨부 설명" style={{ flex: 1 }} /></div>
          <div className="row" style={{ marginTop: 8 }}><label><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> 등록 즉시 에이전트 자동 처리</label></div>
          <div className="row" style={{ marginTop: 12 }}><button className="btn primary" onClick={send}>문의 등록</button>
            {cur && <button className="btn sm" onClick={async () => { await api.putClock(cur.at); bump(); toast('시계를 ' + fmt(cur.at) + '로 맞췄습니다.'); }}>시계를 {fmt(cur.at)}로 맞추기</button>}</div>
          {out && <div className="alert ok" style={{ marginTop: 12 }}>등록됨 — 접수 {fmt(out.inquiry.received_at)}, 상태 <Badge map="inquiry" v={out.inquiry.status} />{out.run && <>, 에이전트 실행 <Badge map="run" v={out.run.status} /></>}{out.agent_error && <> · <span className="badge b-red">{out.agent_error}</span></>}<br />
            {MODE === 'mock' && cur ? <>목 모드에서는 미리 처리해 둔 <Link to={'/inquiries?id=' + cur.inq}>문의 #{cur.inq} ({cur.sc})</Link>에서 "처리 과정 재생"으로 상태 변화를 봅니다.</>
              : <a href="#" onClick={(e) => { e.preventDefault(); nav('/inquiries?id=' + out.inquiry.id); }}>문의 #{out.inquiry.id} 보기 →</a>}</div>}
        </div>
      </div>
    </>
  );
}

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
  async function put(iso: string) { try { await api.putClock(iso); bump(); toast(fmt(iso) + '로 설정'); } catch (e: any) { toast(e.code + ': ' + e.message); } }
  return (
    <>
      <div className="page-head"><div><h1>가상 시계</h1><span className="muted">데모에서 "금요일 밤 22:40", "출고 마감 20분 전"을 재현하려고 backend의 현재 시각을 옮깁니다. 설정한 시각부터 시계는 계속 흐릅니다.</span></div></div>
      <div className="grid2">
        <div className="card"><h2>현재 상태</h2>
          {c && <dl className="kv">
            <dt>현재(가상)</dt><dd><b style={{ fontSize: 18 }}>{fmt(c.now, true)}</b></dd>
            <dt>출처</dt><dd><code>{c.source}</code> {c.source === 'api' ? '(PUT으로 설정)' : c.source === 'env' ? '(.env APP_NOW)' : '(실제 시각)'}</dd>
            <dt>실제 시각</dt><dd>{fmt(c.real_now, true)}</dd><dt>차이</dt><dd>{c.offset_sec}초</dd>
            <dt>영업시간</dt><dd>{c.is_business_hours ? <span className="badge b-green">영업시간</span> : <span className="badge b-red">영업시간 외</span>} <small className="muted">평일 10~17시, 점심 12~13시 제외</small></dd>
            <dt>출고 마감</dt><dd>{c.before_shipping_cutoff ? <span className="badge b-blue">마감 전</span> : <span className="badge b-gray">마감 후</span>} <small className="muted">평일 16:00</small></dd>
            <dt>요일</dt><dd>{c.weekday}</dd></dl>}
          {PHASE2 && <div className="row" style={{ marginTop: 12 }}><button className="btn" onClick={async () => { await api.deleteClock(); bump(); setN((x) => x + 1); }}>실제 시각으로 되돌리기</button></div>}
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
