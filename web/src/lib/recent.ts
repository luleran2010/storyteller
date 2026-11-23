// Recently opened items (documents, calculations, narratives, conversations, projects) per user and browser, for
// the empty search box. A convenience only: kept in localStorage, never sent anywhere.
import { ref } from 'vue'
import { safeStorage } from './storage'

export interface RecentItem { kind: 'document' | 'calc' | 'narrative' | 'chat' | 'project'; label: string; path: string }

const MAX = 8
const key = (user: string) => `st:recent:${user}`
export const recentItems = ref<RecentItem[]>([])

export function loadRecent(user: string) {
  try { recentItems.value = JSON.parse(safeStorage.get(key(user)) ?? '[]') } catch { recentItems.value = [] }
}

export function addRecent(user: string, item: RecentItem) {
  const rest = recentItems.value.filter(r => r.path !== item.path)
  recentItems.value = [item, ...rest].slice(0, MAX)
  safeStorage.set(key(user), JSON.stringify(recentItems.value))
}

/** The recent-item kind of a detail route, or null for routes that are not items. */
export function recentKind(routeName: string, hasProject: boolean, hasId: boolean): RecentItem['kind'] | null {
  if (routeName === 'document') return 'document'
  if (routeName === 'calc') return 'calc'
  if (routeName === 'narrative') return 'narrative'
  if (routeName === 'chat' && hasId) return 'chat'
  if (routeName === 'overview' && hasProject) return 'project'
  return null
}
