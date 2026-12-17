const SESSION_STORAGE_KEY = "adi_clean_session_id";
const API_KEY_STORAGE_KEY = "adi_optional_api_key";

export function getOrCreateSessionId(): string {
  if (typeof window === "undefined") {
    return "session-ssr";
  }
  const existing = window.localStorage.getItem(SESSION_STORAGE_KEY);
  if (existing && /^[A-Za-z0-9._-]{4,80}$/.test(existing)) {
    return existing;
  }
  const generated = `sess_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
  window.localStorage.setItem(SESSION_STORAGE_KEY, generated);
  return generated;
}

export function getStoredApiKey(): string {
  if (typeof window === "undefined") return "";
  return window.sessionStorage.getItem(API_KEY_STORAGE_KEY) ?? "";
}

export function setStoredApiKey(key: string): void {
  if (typeof window === "undefined") return;
  if (key.trim()) {
    window.sessionStorage.setItem(API_KEY_STORAGE_KEY, key.trim());
  } else {
    window.sessionStorage.removeItem(API_KEY_STORAGE_KEY);
  }
}
