import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { ApiError, get, post } from '@/api/client'
import type { Profile, Role, User } from '@/api/types'
import { t } from '@/strings'

// Plan 6 permission table. The server enforces these; the UI uses them to hide or disable actions.
const PERMISSIONS: Record<string, Role[]> = {
  upload: ['analyst', 'head', 'engineer', 'admin'],
  override: ['analyst', 'head'],
  project: ['analyst', 'head', 'engineer', 'sales', 'admin'],
  narrative: ['analyst', 'head', 'engineer', 'sales'],
  chat: ['analyst', 'head', 'engineer', 'sales', 'auditor'],
  calc: ['analyst', 'head', 'engineer', 'sales'],
  approve: ['head'],
  profile: ['head', 'admin'],
  admin: ['admin'],
}
export type Permission = keyof typeof PERMISSIONS
// what each permission allows, for the reason shown next to a disabled action
const ACTIONS: Record<string, string> = {
  upload: 'upload documents', override: 'decide data issues or override values', project: 'change projects or their members',
  narrative: 'write narratives or propose claims', chat: 'ask questions', calc: 'run calculations', approve: 'approve claims or narratives',
  profile: 'edit the company profile', admin: 'manage users',
}

export const useSession = defineStore('session', () => {
  const user = ref<User | null>(null)
  const profile = ref<Profile | null>(null)
  const checked = ref(false)

  async function load(): Promise<User | null> {
    try {
      user.value = await get<User>('/me')
      profile.value = await get<Profile>('/profile')
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 401)) throw e
      user.value = null
    } finally {
      checked.value = true
    }
    return user.value
  }

  async function login(id: string, password: string) {
    user.value = await post<User>('/auth/login', { user: id, password })
    profile.value = await get<Profile>('/profile')
  }

  async function logout() {
    try { await post('/auth/logout') } finally { user.value = null; profile.value = null }
  }

  function can(p: Permission): boolean {
    return !!user.value && PERMISSIONS[p].includes(user.value.role)
  }

  /** Why the current role may not do something, naming the roles that may: shown next to disabled actions. */
  function whyNot(p: Permission, action = ACTIONS[p] ?? 'do this'): string {
    const role = user.value ? t.roles[user.value.role] ?? user.value.role : 'signed out'
    const who = PERMISSIONS[p].map(r => t.roles[r] ?? r)
    return `Your role (${role}) may not ${action}.${who.length ? ` Allowed for: ${who.join(', ')}.` : ''}`
  }

  const initials = computed(() => (user.value?.name ?? '?').split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase())

  return { user, profile, checked, load, login, logout, can, whyNot, initials }
})
