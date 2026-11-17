<script setup lang="ts">
// Status is always visible and never colour alone (plan 0 rule 2, plan 7): icon + text + tone.
import { computed } from 'vue'
import {
  AlertTriangle, Archive, Briefcase, Building2, CheckCircle2, CircleDashed, CircleHelp, Clock, FlaskConical,
  GitCompare, Lightbulb, Ban, Flag, FileClock, PenLine, Eye, XCircle,
} from 'lucide-vue-next'
import { t } from '@/strings'

const props = defineProps<{ status: string; label?: string; title?: string }>()

const MAP: Record<string, { tone: string; icon: unknown }> = {
  current: { tone: 'success', icon: CheckCircle2 },
  ok: { tone: 'success', icon: CheckCircle2 },
  approved: { tone: 'success', icon: CheckCircle2 },
  active: { tone: 'success', icon: CheckCircle2 },
  resolved: { tone: 'success', icon: CheckCircle2 },
  superseded: { tone: 'neutral', icon: Archive },
  archived: { tone: 'neutral', icon: Archive },
  expired: { tone: 'warning', icon: FileClock },
  stale: { tone: 'warning', icon: Clock },
  outdated: { tone: 'warning', icon: Clock },
  conflict: { tone: 'error', icon: GitCompare },
  rejected: { tone: 'error', icon: XCircle },
  mismatch: { tone: 'error', icon: AlertTriangle },
  open: { tone: 'warning', icon: AlertTriangle },
  flagged: { tone: 'warning', icon: Flag },
  what_if: { tone: 'purple', icon: FlaskConical },
  'what-if': { tone: 'purple', icon: FlaskConical },
  project_assumption: { tone: 'info', icon: Briefcase },
  company: { tone: 'neutral', icon: Building2 },
  assumption: { tone: 'neutral', icon: Lightbulb },
  synthetic: { tone: 'purple', icon: FlaskConical },
  pending: { tone: 'warning', icon: CircleDashed },
  in_review: { tone: 'info', icon: Eye },
  drafted: { tone: 'info', icon: PenLine },
  draft: { tone: 'info', icon: PenLine },
  planned: { tone: 'neutral', icon: PenLine },
  overridden: { tone: 'neutral', icon: Flag },
  unverified: { tone: 'neutral', icon: CircleHelp },
  untraced: { tone: 'neutral', icon: Ban },
  reported: { tone: 'neutral', icon: CheckCircle2 },
}

const spec = computed(() => MAP[props.status] ?? { tone: 'neutral', icon: CircleHelp })
const text = computed(() => props.label ?? t.status[props.status] ?? props.status.replace(/_/g, ' '))
</script>

<template>
  <span class="badge" :class="`tone-${spec.tone}`" :title="title" :data-status="status">
    <component :is="spec.icon" aria-hidden="true" />{{ text }}
  </span>
</template>
