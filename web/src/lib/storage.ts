// localStorage that never throws (private windows, blocked storage). Used only for per-browser conveniences:
// theme and the last project per user (plan 4.3); everything else lives on the server.
export const safeStorage = {
  get(key: string): string | null {
    try { return window.localStorage.getItem(key) } catch { return null }
  },
  set(key: string, value: string | null) {
    try {
      if (value === null) window.localStorage.removeItem(key)
      else window.localStorage.setItem(key, value)
    } catch { /* ignore */ }
  },
}
