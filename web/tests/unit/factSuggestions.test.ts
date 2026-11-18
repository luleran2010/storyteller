// A suggested figure that disagrees with the value in use shows the conflict; accepting it is still possible.
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import FactSuggestions from '@/components/FactSuggestions.vue'
import type { FactSuggestion } from '@/api/types'

function suggestion(conflict: FactSuggestion['conflict']): FactSuggestion {
  return {
    id: 1, doc_id: 'd.csv', key: 'vessel.V15.avg_load', entity_id: 'V15', label: 'average engine load', value: '55.8', unit: '%',
    quote: 'Lofoten Mist | W-34DF | 2 | 2025-01 | 464 | 55.8', locator: 'line 3', status: 'open', created_at: '',
    decided_by: null, decided_at: null, reason: null, conflict,
  }
}
function render(s: FactSuggestion) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } })
  queryClient.setQueryData(['fact-suggestions', 'd.csv'], [s])
  return mount(FactSuggestions, {
    props: { docId: 'd.csv', docType: 'Vessel telemetry' },
    global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient }]], stubs: { RouterLink: true } },
  })
}

describe('FactSuggestions', () => {
  it('shows the value in use when a suggested figure disagrees with it', () => {
    const w = render(suggestion({ value: '59.8', unit: '%', rule: 'vessel.*.avg_load', source: 'fleet/telemetry/V15.csv', locator: 'column AvgLoad_%', manual: false }))
    const note = w.get('[data-testid="suggestion-conflict"]')
    expect(note.text()).toContain('the value in use is 59.8 % from V15.csv, column AvgLoad_%')
    expect(note.text()).toContain('Accepting opens a data issue')
    expect(w.find('[data-testid="accept-suggestion"]').exists()).toBe(true)
  })
  it('says a manual value stays in use', () => {
    const w = render(suggestion({ value: '60', unit: '%', rule: 'manual', source: null, locator: null, manual: true }))
    expect(w.get('[data-testid="suggestion-conflict"]').text()).toContain('It is a manual value, so it stays in use')
  })
  it('shows no conflict for a new figure', () => {
    expect(render(suggestion(null)).find('[data-testid="suggestion-conflict"]').exists()).toBe(false)
  })
})
