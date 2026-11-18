import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { ApiError, get, post } from '@/api/client'
import type { Profile, Role, User } from '@/api/types'

// Plan 6 permission table. The server enforces these; the UI uses them to hide or disable actions.
const PERMISSIONS: Record<string, Role[]> = {
  upload: ['analyst', 'head', 'engineer', 'admin'],
  override: ['analyst', 'head'],
  project: ['analyst', 'head', 'engineer', 'sales', 'admin'],
  assumption: ['analyst', 'head', 'sales'],
  narrative: ['analyst', 'head', 'engineer', 'sales'],
  chat: ['analyst', 'head', 'engineer', 'sales', 'auditor'],
  calc: ['analyst', 'head', 'engineer', 'sales'],
  approve: ['head'],
  profile: ['head', 'admin'],
  admin: ['admin'],
}
export type Permission = keyof typeof PERMISSIONS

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

  const initials = computed(() => (user.value?.name ?? '?').split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase())

  return { user, profile, checked, load, login, logout, can, initials }
})
