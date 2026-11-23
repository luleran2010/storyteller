// Sidebar counts in the current project scope: where work is waiting. Each query uses the same key as the page that
// lists the items (DataHealth, RequestsView, ClaimsView, NarrativesView), so the counts share their cache and match
// the page. Nothing is counted that the page itself would not show.
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { Claim, DataRequest, NarrativeRow, Overview } from '@/api/types'
import { useSession } from '@/stores/session'

export interface NavBadge { count: number; title: string }

export function useNavBadges() {
  const route = useRoute()
  const session = useSession()
  const projectId = computed(() => (typeof route.query.project === 'string' ? route.query.project : null))
  const scope = computed(() => (projectId.value ? { project: projectId.value } : {}))
  const enabled = computed(() => !!session.user)

  const overview = useQuery({ queryKey: computed(() => ['overview', projectId.value ?? '']), enabled,
    queryFn: () => get<Overview>('/overview', scope.value) })
  const requests = useQuery({
    queryKey: computed(() => ['requests', { view: 'asked_of', status: 'open', project: projectId.value ?? '' }]), enabled,
    queryFn: () => get<DataRequest[]>('/requests', { view: 'asked_of', status: 'open', project: projectId.value ?? '' }),
  })
  const claims = useQuery({ queryKey: computed(() => ['claims', projectId.value ?? '']), enabled,
    queryFn: () => get<Claim[]>('/claims', scope.value) })
  const narratives = useQuery({ queryKey: computed(() => ['narratives', projectId.value ?? '']), enabled,
    queryFn: () => get<NarrativeRow[]>('/narratives', scope.value) })

  const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

  return computed<Record<string, NavBadge | undefined>>(() => {
    const out: Record<string, NavBadge | undefined> = {}
    const o = overview.data.value
    if (o) {
      const issues = Object.values(o.open_issues ?? {}).reduce((a, b) => a + (b ?? 0), 0)
      if (issues) out.issues = { count: issues, title: `${plural(issues, 'open data issue')}` }
      if (o.stale_traces) out.calcs = { count: o.stale_traces, title: `${plural(o.stale_traces, 'stale calculation')}` }
    }
    const asked = requests.data.value?.length ?? 0
    if (asked) out.requests = { count: asked, title: `${plural(asked, 'open request')} asked of you` }
    const pending = (claims.data.value ?? []).filter(c => c.status === 'pending').length
    if (pending) out.claims = { count: pending, title: `${plural(pending, 'claim')} waiting for approval` }
    const review = (narratives.data.value ?? []).filter(n => n.status === 'in_review').length
    if (review) out.narratives = { count: review, title: `${plural(review, 'narrative')} in review` }
    return out
  })
}
