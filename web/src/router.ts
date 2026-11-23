import { createRouter, createWebHistory, type LocationQuery, type RouteRecordRaw } from 'vue-router'
import { useSession } from '@/stores/session'
import { lastProjectKey } from '@/composables/useScope'
import { safeStorage } from '@/lib/storage'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { public: true } },
  { path: '/', name: 'overview', component: () => import('@/views/OverviewView.vue') },
  // the project list is the All-projects overview
  { path: '/projects', redirect: { name: 'overview', query: { scope: 'all' } } },
  // a project's page is its overview (the overview with the project selected); old links and project chips land there
  { path: '/projects/:id', name: 'project', redirect: to => ({ name: 'overview', query: { ...to.query, project: String(to.params.id) } }) },
  { path: '/documents', name: 'documents', component: () => import('@/views/DocumentsView.vue') },
  { path: '/documents/:id(.*)', name: 'document', component: () => import('@/views/DocumentView.vue') },
  { path: '/facts', name: 'facts', component: () => import('@/views/FactsView.vue') },
  { path: '/issues', name: 'issues', component: () => import('@/views/IssuesView.vue') },
  { path: '/calcs', name: 'calcs', component: () => import('@/views/CalcsView.vue') },
  { path: '/calcs/:id', name: 'calc', component: () => import('@/views/CalcView.vue') },
  { path: '/requests', name: 'requests', component: () => import('@/views/RequestsView.vue') },
  { path: '/narratives', name: 'narratives', component: () => import('@/views/NarrativesView.vue') },
  { path: '/narratives/:id', name: 'narrative', component: () => import('@/views/NarrativeView.vue') },
  { path: '/chat/:id?', name: 'chat', component: () => import('@/views/ChatView.vue') },
  { path: '/claims', name: 'claims', component: () => import('@/views/ClaimsView.vue') },
  { path: '/settings', name: 'settings', component: () => import('@/views/SettingsView.vue') },
  { path: '/audit', name: 'audit', component: () => import('@/views/AuditView.vue') },
  { path: '/:rest(.*)*', redirect: '/' },
]

export const router = createRouter({ history: createWebHistory(), routes })

let firstNavigation = true
let explicitAll = false   // the previous navigation chose "All projects": do not carry the old scope over

// List memory: the last query (filters, tab, selection) of each list page per project scope. Going from a detail page
// back to its list (breadcrumb, sidebar) without filters of its own returns to that query, so the list looks as it
// was left; the list keeps its filters in the URL (useUrlFilters) and AppShell restores the scroll position.
const LIST_OF: Record<string, string> = { document: 'documents', calc: 'calcs', narrative: 'narratives' }
const LISTS = new Set(Object.values(LIST_OF))
const listMemory = new Map<string, LocationQuery>()
const memoryKey = (name: string, project: unknown) => `${name}|${typeof project === 'string' ? project : ''}`
router.afterEach((to, _from, failure) => {
  if (!failure && LISTS.has(String(to.name)) && !to.query.new) listMemory.set(memoryKey(String(to.name), to.query.project), to.query)
})

router.beforeEach(async (to, from) => {
  const session = useSession()
  if (!session.checked) await session.load()
  if (!to.meta.public && !session.user) {
    return { name: 'login', query: to.fullPath !== '/' ? { next: to.fullPath } : {} }
  }
  if (to.name === 'login' && session.user) return { path: '/' }
  if (LIST_OF[String(from.name)] === to.name && Object.keys(to.query).every(k => k === 'project')) {
    const saved = listMemory.get(memoryKey(String(to.name), to.query.project ?? from.query.project))
    if (saved && Object.keys(saved).some(k => k !== 'project')) return { name: to.name, query: saved, hash: to.hash }
  }
  if (to.meta.public || 'project' in to.query) { firstNavigation = false; return true }

  // Project scope (plan 4.3): ?project= in the URL always wins; links inside the app keep the scope;
  // a fresh visit without ?project= restores the user's last project; ?scope=all is the explicit "All".
  if ('scope' in to.query) {
    const query: LocationQuery = { ...to.query }
    delete query.scope
    explicitAll = true
    return { path: to.path, query, hash: to.hash, replace: true }
  }
  let project: string | undefined
  if (explicitAll) {
    explicitAll = false
  } else if (firstNavigation || from.name === 'login') {
    project = safeStorage.get(lastProjectKey(session.user!.id)) || undefined
  } else if (typeof from.query.project === 'string') {
    project = from.query.project
  }
  firstNavigation = false
  if (project) return { path: to.path, query: { ...to.query, project }, hash: to.hash, replace: true }
  return true
})

/** Route path of a document: corpus paths keep their slashes, so links stay readable and shareable. */
export function docPath(id: string): string {
  return '/documents/' + id.split('/').map(encodeURIComponent).join('/')
}
