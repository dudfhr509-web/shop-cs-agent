// 모델 비교 채팅(/admin/compare, 개발용): 같은 질문을 두 모델에 동시에 보내 답을 나란히 본다. 사이드바에 링크 없음, 주소로만 연다.
// 매번 독립 비교(이전 대화를 모델에 이어 보내지 않음). 지나간 비교는 위→아래로 기록처럼 쌓인다. 모델 출력·생각 과정은 텍스트로만 그린다.
import { useRef, useState } from 'react';
import { api } from '../api';
import { compareError } from '../labels';
import type { CompareResult } from '../types';

type Turn = { id: number; message: string; budget: number; results: CompareResult[] | null; fail: string | null; at: Date };
const DEFAULT_BUDGET = 1024, MAX_BUDGET = 8192;
const NAMES = ['Qwen', 'Gemma'];
const EXAMPLES = ['배송이 늦는 고객에게 사과 답변', '반품 가능 기간 안내 문구', '환불 지연 양해 요청'];
const clamp = (n: number) => Math.max(0, Math.min(MAX_BUDGET, Math.round(Number.isFinite(n) ? n : DEFAULT_BUDGET)));
const hm = (d: Date) => d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });

function failText(e: any) {
  return e?.code === 'AGENT_UNAVAILABLE' || e?.code === 'NETWORK' ? '비교 서비스에 연결할 수 없어요' : '비교를 처리하지 못했어요';
}

function Card({ name, result, pending, fail, other, onRetry }: { name: string; result?: CompareResult; pending: boolean; fail: string | null; other?: CompareResult; onRetry: () => void }) {
  const [open, setOpen] = useState(false); // 생각 과정은 기본 접힘
  const [copied, setCopied] = useState(false);
  const label = result?.label || name;
  const err = fail ? { text: fail } : result && !result.ok ? { text: compareError(result.error_code, result.error_message) } : null;
  const ok = result && result.ok ? result : null;
  const both = ok && other && other.ok ? other : null; // 더 빠름/더 긺 은 둘 다 성공일 때만
  const state = pending ? 'busy' : err ? 'err' : 'ok';
  async function copy() {
    if (!ok) return;
    try { await navigator.clipboard.writeText(ok.answer); setCopied(true); window.setTimeout(() => setCopied(false), 1500); } catch { /* 복사 권한 없음: 무시 */ }
  }
  return (
    <div className={'cmp-card ' + state}>
      <div className="cmp-head">
        <span className={'cmp-dot ' + state} />
        <b>{label}</b>
        <span className={'cmp-state ' + state}>{state === 'busy' ? '응답 중' : state === 'err' ? '오류' : '연결됨'}</span>
        <span className="cmp-badges">
          {both && ok && ok.elapsed_sec < (both as any).elapsed_sec && <span className="badge b-green">더 빠름</span>}
          {both && ok && ok.chars > (both as any).chars && <span className="badge b-purple">더 긺</span>}
        </span>
      </div>
      {pending && (
        <div className="cmp-body">
          <div className="cmp-skel"><i style={{ width: '100%' }} /><i style={{ width: '92%' }} /><i style={{ width: '78%' }} /><i style={{ width: '55%' }} /></div>
          <div className="cmp-wait"><span className="cmp-dots"><i /><i /><i /></span> 생각하는 중…</div>
        </div>
      )}
      {!pending && err && (
        <div className="cmp-body">
          <div className="cmp-err">
            <b>⚠ {err.text}</b>
            <p>다른 모델의 답은 그대로 볼 수 있어요.</p>
            <button className="btn primary sm" onClick={onRetry}>다시 비교하기</button>
          </div>
        </div>
      )}
      {!pending && ok && (
        <>
          <div className="cmp-body">
            <div className="cmp-text">{ok.answer}</div>
            {ok.thinking ? (
              <>
                <button className="cmp-link" onClick={() => setOpen(!open)}>{open ? '▾ 생각 과정 접기' : '▸ 생각 과정 펼치기'}</button>
                {open && <div className="cmp-think">{ok.thinking}</div>}
              </>
            ) : null}
          </div>
          <div className="cmp-foot">
            <span>응답 <b>{ok.elapsed_sec}초</b></span><span>토큰 <b>{ok.tokens}</b></span><span>글자 <b>{ok.chars}</b></span>
            <button className="btn sm" onClick={copy}>{copied ? '복사됨' : '복사'}</button>
          </div>
        </>
      )}
    </div>
  );
}

export default function Compare() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState('');
  const [budget, setBudget] = useState(DEFAULT_BUDGET);
  const seq = useRef(0);
  const busy = turns.some((t) => !t.results && !t.fail);

  function run(id: number, message: string, b: number) {
    setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, results: null, fail: null } : t)));
    api.compare(message, b).then(
      (r) => setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, results: r.results } : t))),
      (e) => setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, fail: failText(e) } : t))),
    );
  }
  function send() {
    const message = text.trim();
    if (!message || busy) return;
    const id = ++seq.current, b = clamp(budget);
    setTurns((ts) => [...ts, { id, message, budget: b, results: null, fail: null, at: new Date() }]);
    setText('');
    run(id, message, b);
  }
  const last = turns[turns.length - 1];
  const chip = (i: number): 'ok' | 'busy' | 'err' => {
    if (!last) return 'ok';
    if (!last.results && !last.fail) return 'busy';
    if (last.fail) return 'err';
    const r = last.results![i];
    return !r || !r.ok ? 'err' : 'ok';
  };
  const chipName = (i: number) => last?.results?.[i]?.label || NAMES[i];
  const CHIP = { ok: '연결됨', busy: '응답 중', err: '오류' };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>모델 비교 채팅 <span className="badge b-gray">개발용 · 고객 화면과 별개</span></h1>
          <p className="muted">같은 질문을 두 모델에 동시에 보내 답을 나란히 비교합니다. 매번 독립된 비교라 이전 대화를 모델에 이어 보내지 않습니다.</p>
        </div>
        <div className="cmp-chips">{[0, 1].map((i) => <span key={i} className={'cmp-chip ' + chip(i)}><span className={'cmp-dot ' + chip(i)} />{chipName(i)} {CHIP[chip(i)]}</span>)}</div>
      </div>

      <div className="card cmp-set">
        <b>생각 설정</b><span className="muted">두 모델에 같이 적용돼요</span>
        <div className="cmp-set-row">
          <label>생각 길이</label>
          <input type="range" min={0} max={MAX_BUDGET} step={64} value={budget} onChange={(e) => setBudget(clamp(+e.target.value))} aria-label="생각 길이" />
          <div className="cmp-step">
            <button onClick={() => setBudget(clamp(budget - 256))} aria-label="줄이기">−</button>
            <input type="number" min={0} max={MAX_BUDGET} value={budget} onChange={(e) => setBudget(e.target.value === '' ? 0 : +e.target.value)} onBlur={() => setBudget(clamp(budget))} aria-label="생각 길이 숫자" />
            <button onClick={() => setBudget(clamp(budget + 256))} aria-label="늘리기">+</button>
          </div>
          <span className="muted">토큰 · {budget === 0 ? '0이면 생각하지 않아요' : `0~${MAX_BUDGET}, 숫자가 클수록 오래 생각해요 · 기본 ${DEFAULT_BUDGET}`}</span>
        </div>
      </div>

      <div className="card cmp-stage">
        {turns.length === 0 && (
          <div className="cmp-empty">
            <div className="cmp-pair"><span>Qwen</span><span>Gemma</span></div>
            <h3>같은 질문을 두 모델에 동시에 보내 답을 나란히 비교해요</h3>
            <p className="muted">아래 입력창에 질문을 쓰고 보내 보세요. 답이 오면 이 자리에 왼쪽·오른쪽으로 나란히 보여요.</p>
            <small className="muted">예시 질문</small>
            <div className="cmp-ex">{EXAMPLES.map((x) => <button key={x} onClick={() => setText(x)}>{x}</button>)}</div>
          </div>
        )}
        {turns.map((t) => {
          const pending = !t.results && !t.fail;
          return (
            <div key={t.id} className="cmp-turn">
              <div className="cmp-user"><div className="cmp-bub">{t.message}</div><small className="muted">{hm(t.at)} · 두 모델에 같이 보냄 · 생각 길이 {t.budget}</small></div>
              <div className="cmp-grid">
                {[0, 1].map((i) => (
                  <Card key={i} name={NAMES[i]} result={t.results?.[i]} pending={pending} fail={t.fail} other={t.results?.[1 - i]} onRetry={() => run(t.id, t.message, t.budget)} />
                ))}
              </div>
            </div>
          );
        })}
      </div>

      <div className="card cmp-input">
        <div className="cmp-row">
          <textarea value={text} disabled={busy} rows={2} placeholder={busy ? '답이 올 때까지 입력이 잠겨 있어요' : '두 모델에 같이 보낼 질문을 입력하세요'} maxLength={4000}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
          <div className="cmp-btns">
            <button className="btn primary" disabled={busy || !text.trim()} onClick={send}>전송</button>
            <button className="btn" disabled={busy || turns.length === 0} onClick={() => setTurns([])}>대화 초기화</button>
          </div>
        </div>
        <small className="muted">Enter로 전송 · Shift+Enter로 줄바꿈 · 한 번 보내면 두 모델을 한 번씩, 모두 2회 호출해요</small>
      </div>
    </>
  );
}
