// 실제 backend 호출 (VITE_API_MODE=real). /api 는 Vite 프록시로 :8000 에 간다(아키텍처 11장).
import type { ApiError } from '../types';

export const TOKEN_KEY = 'token';

export async function http<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers.Authorization = 'Bearer ' + token;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let res: Response;
  try {
    res = await fetch('/api' + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw { code: 'NETWORK', message: 'backend(:8000)에 연결할 수 없습니다.' } as ApiError;
  }
  if (res.status === 401 && path !== '/auth/login') {
    localStorage.removeItem(TOKEN_KEY);
    window.dispatchEvent(new Event('auth:logout'));
  }
  const text = await res.text();
  const json = text ? JSON.parse(text) : null;
  if (!res.ok) throw ((json && json.error) || { code: 'INTERNAL', message: 'HTTP ' + res.status }) as ApiError;
  return json as T;
}

export function qs(params: Record<string, string | number | null | undefined>): string {
  const p = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '');
  return p.length ? '?' + p.map(([k, v]) => k + '=' + encodeURIComponent(String(v))).join('&') : '';
}
