// The bearer token stays in this tab and is never placed in URLs or persistent localStorage.
const SESSION_KEY = 'zhiyin.session.v1';

export function readSession() {
  try {
    return sessionStorage.getItem(SESSION_KEY) || '';
  } catch {
    return '';
  }
}

export function saveSession(token) {
  sessionStorage.setItem(SESSION_KEY, token);
}

export function clearSession() {
  sessionStorage.removeItem(SESSION_KEY);
}

export async function api(path, options = {}, { redirectOnUnauthorized = true } = {}) {
  const headers = new Headers(options.headers);
  const token = readSession();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(`/api/v1${path}`, { ...options, headers, cache: 'no-store' });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ message: '请求失败，请稍后重试' }));
    if (response.status === 401 && redirectOnUnauthorized) {
      clearSession();
      location.replace('/login?expired=1');
    }
    throw Object.assign(new Error(error.message || '请求失败，请稍后重试'), {
      status: response.status,
      code: error.code,
    });
  }
  return response.status === 204 ? null : (await response.json()).data;
}

export async function requireUser() {
  if (!readSession()) {
    location.replace('/login');
    return null;
  }
  return await api('/auth/me');
}

export function jsonOptions(method, data) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) };
}
