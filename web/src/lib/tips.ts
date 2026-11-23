// First-visit page tips: dismissed per user and page in localStorage (a convenience, never sent anywhere).
import { ref } from 'vue'
import { safeStorage } from './storage'

const key = (user: string) => `st:tipsSeen:${user}`
/** Bumped when tips are reset, so open tips re-read their state. */
export const tipsVersion = ref(0)

function seen(user: string): string[] {
  try { return JSON.parse(safeStorage.get(key(user)) ?? '[]') } catch { return [] }
}
export function tipSeen(user: string, page: string): boolean { return seen(user).includes(page) }
export function dismissTip(user: string, page: string) {
  safeStorage.set(key(user), JSON.stringify([...new Set([...seen(user), page])]))
  tipsVersion.value++
}
export function dismissAllTips(user: string, pages: string[]) {
  safeStorage.set(key(user), JSON.stringify([...new Set([...seen(user), ...pages])]))
  tipsVersion.value++
}
export function resetTips(user: string) { safeStorage.set(key(user), null); tipsVersion.value++ }
