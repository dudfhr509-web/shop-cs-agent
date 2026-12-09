// 로그인 사용자, 화면 갱신 신호, 셀러 비서용 페이지 맥락을 모든 화면이 함께 쓴다
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api } from './api';
import type { PageContext, User } from './types';

export interface PageCtx extends PageContext { label: string }

interface Store {
  user: User | null;
  setUser: (u: User | null) => void;
  tick: number;               // 상태를 바꾼 뒤 bump() → 메뉴 건수·현황이 다시 읽힌다
  bump: () => void;
  pageCtx: PageCtx | null;    // 셀러 비서 page_context (DOM 텍스트가 아니라 라우트에서 만든다, 아키텍처 11장)
  setPageCtx: (c: PageCtx | null) => void;
  toast: (msg: string) => void;
  toastMsg: string;
}
const Ctx = createContext<Store>(null as any);
export const useStore = () => useContext(Ctx);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [tick, setTick] = useState(0);
  const [pageCtx, setPageCtxRaw] = useState<PageCtx | null>(null);
  const [toastMsg, setToast] = useState('');
  const bump = useCallback(() => setTick((t) => t + 1), []);
  const setPageCtx = useCallback((c: PageCtx | null) => setPageCtxRaw((old) => (JSON.stringify(old) === JSON.stringify(c) ? old : c)), []);
  const toast = useCallback((msg: string) => { setToast(msg); window.setTimeout(() => setToast(''), 2600); }, []);

  useEffect(() => {
    if (!api.hasToken()) { setReady(true); return; }
    api.me().then(setUser).catch(() => api.logout()).finally(() => setReady(true));
    const off = () => setUser(null);
    window.addEventListener('auth:logout', off);
    return () => window.removeEventListener('auth:logout', off);
  }, []);

  if (!ready) return null;
  return <Ctx.Provider value={{ user, setUser, tick, bump, pageCtx, setPageCtx, toast, toastMsg }}>{children}</Ctx.Provider>;
}

// 화면이 자기 맥락을 알린다. 화면을 떠나면 지운다.
export function usePageContext(c: PageCtx | null) {
  const { setPageCtx } = useStore();
  const key = JSON.stringify(c);
  useEffect(() => { setPageCtx(c); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setPageCtx(null), [setPageCtx]);
}

// 비동기 로드 도우미: deps 나 tick 이 바뀌면 다시 읽는다
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []): { data: T | null; error: any; reload: () => void } {
  const { tick } = useStore();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<any>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    let alive = true;
    fn().then((d) => { if (alive) { setData(d); setError(null); } }).catch((e) => { if (alive) setError(e); });
    return () => { alive = false; };
  }, [tick, n, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, reload: () => setN((x) => x + 1) };
}
