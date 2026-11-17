import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { Project } from '@/api/types'
import { useSession } from '@/stores/session'
import { safeStorage } from '@/lib/storage'

export const lastProjectKey = (user: string) => `st:lastProject:${user}`
const recentKey = (user: string) => `st:recentProjects:${user}`

export function useProjects() {
  return useQuery({ queryKey: ['projects'], queryFn: () => get<Project[]>('/projects'), staleTime: 60_000 })
}

/** The project scope of the current screen (plan 4.3): `?project=<id>` in the URL, or none for "All". */
export function useScope() {
  const route = useRoute()
  const router = useRouter()
  const session = useSession()
  const projects = useProjects()

  const projectId = computed(() => (typeof route.query.project === 'string' ? route.query.project : null))
  const project = computed(() => projects.data.value?.find(p => p.id === projectId.value) ?? null)

  function recent(): string[] {
    const raw = session.user ? safeStorage.get(recentKey(session.user.id)) : null
    try { return raw ? JSON.parse(raw) : [] } catch { return [] }
  }

  function setProject(id: string | null) {
    if (session.user) {
      safeStorage.set(lastProjectKey(session.user.id), id ?? '')
      if (id) safeStorage.set(recentKey(session.user.id), JSON.stringify([id, ...recent().filter(r => r !== id)].slice(0, 5)))
    }
    const query = { ...route.query }
    if (id) query.project = id
    else { delete query.project; query.scope = 'all' }
    router.replace({ query })
  }

  /** Query parameters for API list calls in the current scope. */
  const scopeQuery = computed(() => (projectId.value ? { project: projectId.value } : {}))

  return { projectId, project, projects, setProject, recent, scopeQuery }
}
