// 화면 표기(시안 common.js 의 라벨 표를 그대로 씀)
// @ts-ignore 목 데이터는 JS
import * as DB from '../api/mock/db.js';
import { ICON } from './icons';
import type { ReactNode } from 'react';

const D: any = DB;
export const L: Record<string, Record<string, [string, string]>> = D.L;
export const CHANNEL: Record<string, string> = D.CHANNEL;
export const QTYPE: Record<string, string> = D.QTYPE;
export const APKIND: Record<string, string> = D.APKIND;
export const REASON: Record<string, string> = D.REASON;
export const PAYER: Record<string, string> = D.PAYER;
export const ACTOR: Record<string, string> = D.ACTOR;
export const TOOL_KO: Record<string, string> = D.TOOL_KO;
export const fmt: (iso?: string | null, withSec?: boolean) => string = D.fmt;
export const fmtDate: (ymd?: string | null) => string = D.fmtDate;
export const won: (n?: number | null) => string = D.won;
export const mask: (s: string) => string = D.mask;
export const parse: (iso: string) => number = D.parse;

export function Badge({ map, v }: { map: string; v: string }) {
  const x = (L[map] || {})[v] || [v, 'b-gray'];
  return <span className={'badge ' + x[1]}>{x[0]}</span>;
}
export const label = (map: string, v: string) => ((L[map] || {})[v] || [v])[0];

export function Icon({ n, cls }: { n: string; cls?: string }) {
  return <svg className={'i ' + (cls || '')} viewBox="0 0 24 24" dangerouslySetInnerHTML={{ __html: ICON[n] || '' }} />;
}

export function waitText(m: number) { const h = Math.floor(m / 60), mm = m % 60; return h ? `${h}시간 ${mm}분` : `${mm}분`; }

// [ … ] 빈칸과 금액·날짜를 강조(승인 카드 미리보기)
export const HOLE = /\[[^\]]*입력\]|\[[^\]]{1,10}\]/;
export function highlightPromises(text: string): ReactNode[] {
  const re = /(\[[^\]]{1,12}\]|\d{1,3}(?:,\d{3})*원|\d+\/\d+\([^)]+\)|\d+월 [^\s]+ 주(?:\([^)]*\))?)/g;
  return text.split(re).map((part, i) => (i % 2 ? <span key={i} className="promise">{part}</span> : part));
}

// 비서 답변: 마크다운 부분집합(목록·굵게·인라인 코드)만 그린다(4-2 답변 검사 규칙과 같은 범위)
function inline(s: string, key: string): ReactNode[] {
  return s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) =>
    p.startsWith('**') && p.endsWith('**') ? <b key={key + i}>{p.slice(2, -2)}</b> : p.startsWith('`') && p.endsWith('`') ? <code key={key + i}>{p.slice(1, -1)}</code> : p);
}
export function Markdown({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const items = list.items.map((it, i) => <li key={i}>{inline(it, 'l' + i)}</li>);
    out.push(list.ordered ? <ol key={out.length}>{items}</ol> : <ul key={out.length}>{items}</ul>);
    list = null;
  };
  text.split('\n').forEach((line, i) => {
    const ul = /^\s*- (.*)$/.exec(line), ol = /^\s*\d+\. (.*)$/.exec(line);
    if (ul || ol) {
      const ordered = !!ol;
      if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; }
      list.items.push((ul || ol)![1]);
    } else {
      flush();
      if (line.trim()) out.push(<div key={'p' + i}>{inline(line, 'p' + i)}</div>);
    }
  });
  flush();
  return <>{out}</>;
}
