// 위험 표현("걸린 표현") 목록. 경고 띠 바로 아래에 종류별 한 줄씩. snippet 은 고객 원문이므로 JSX 텍스트로만 렌더링(HTML 해석 안 함).
import type { RiskMatch } from '../types';
import { riskLabel, riskTitle } from '../labels';

export default function RiskMatches({ items }: { items?: RiskMatch[] | null }) {
  const list = Array.isArray(items) ? items.filter((m) => m && (m.pattern || m.snippet)) : [];
  if (!list.length) return null;
  return (
    <div className="risk-matches">
      {list.map((m, i) => (
        <div key={i} className="risk-line">
          <span className="badge b-red"><span title={riskTitle(m.type)}>{riskLabel(m.type)}</span></span>
          <span>걸린 표현: <b className="risk-pat">{m.pattern}</b>{m.snippet ? <> — <span className="risk-snip">{m.snippet}</span></> : null}</span>
        </div>
      ))}
    </div>
  );
}
