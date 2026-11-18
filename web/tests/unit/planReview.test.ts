// A rejected or pending claim in the content plan blocks the draft until it is removed (plan 3.5 step 2).
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import PlanReview from '@/components/PlanReview.vue'
import type { Narrative } from '@/api/types'

function narrative(flags: Narrative['plan_flags']): Narrative {
  return {
    id: 'n1', request: 'r', audience: 'customer', project_id: null, status: 'planned', updated_at: '', text: null,
    plan: [{ id: 'p1', kind: 'value', bindings: [], intent: 'W-32DF is a zero-emission ready engine.' }],
    plan_flags: flags, book: [], consistency: null, citations: null, traces: null, removed: null, overrides: [],
    comments: [], created_by: 'anna', created_at: '', approved_by: null, approved_at: null,
  }
}
function render(n: Narrative) {
  return mount(PlanReview, {
    props: { narrative: n, canEdit: true },
    global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: new QueryClient() }]] },
  })
}

describe('PlanReview', () => {
  it('blocks the draft while an unapproved claim is in the plan', () => {
    const w = render(narrative([{ id: 'p1-claim', check: 'claim', statement: 'p1', message: 'claim C02 is rejected in the claim register' }]))
    expect(w.get('[data-testid="write-draft"]').attributes('disabled')).toBeDefined()
    expect(w.text()).toContain('claim C02 is rejected')
    expect(w.text()).toContain('Remove this statement to continue')
  })
  it('allows the draft when only warnings remain', () => {
    const w = render(narrative([{ id: 'p1-C4', check: 'C4', statement: 'p1', message: 'needs a hedge' }]))
    expect(w.get('[data-testid="write-draft"]').attributes('disabled')).toBeUndefined()
  })
})
