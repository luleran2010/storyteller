<script setup lang="ts">
// ST / StatusBadge. Status is always visible and never colour alone (plan 0 rule 2, plan 7): icon + text + tone.
// Icons follow the design (Remix names in brackets): current (checkbox-circle), superseded (archive),
// expired (hourglass), stale (history), conflict (error-warning), what-if (loop-right),
// project (briefcase), company level (building-2), unverified (question).
import { computed } from 'vue'
import {
  AlertCircle, Archive, Briefcase, Building2, CheckCircle2, CircleHelp, Clock, Repeat, Hourglass, History,
  Lightbulb, Ban, Flag, PenLine, XCircle, Loader, FlaskConical, RotateCcw,
} from 'lucide-vue-next'
import { t } from '@/strings'
import { GLOSSARY, STATUS_TERM } from '@/lib/guide'

const props = defineProps<{ status: string; label?: string; title?: string; plain?: boolean }>()

const MAP: Record<string, { tone: string; icon: unknown }> = {
  current: { tone: 'success', icon: CheckCircle2 },
  ok: { tone: 'success', icon: CheckCircle2 },
  approved: { tone: 'success', icon: CheckCircle2 },
  active: { tone: 'success', icon: CheckCircle2 },
  resolved: { tone: 'success', icon: CheckCircle2 },
  superseded: { tone: 'neutral', icon: Archive },
  archived: { tone: 'neutral', icon: Archive },
  expired: { tone: 'warning', icon: Hourglass },
  stale: { tone: 'warning', icon: History },
  outdated: { tone: 'warning', icon: History },
  conflict: { tone: 'error', icon: AlertCircle },
  rejected: { tone: 'error', icon: XCircle },
  mismatch: { tone: 'error', icon: AlertCircle },
  open: { tone: 'warning', icon: AlertCircle },
  flagged: { tone: 'warning', icon: Flag },
  what_if: { tone: 'purple', icon: Repeat },
  'what-if': { tone: 'purple', icon: Repeat },
  project: { tone: 'info', icon: Briefcase },
  company: { tone: 'company', icon: Building2 },
  assumption: { tone: 'neutral', icon: Lightbulb },
  synthetic: { tone: 'purple', icon: FlaskConical },
  pending: { tone: 'warning', icon: Clock },
  in_review: { tone: 'info', icon: Hourglass },
  changes_requested: { tone: 'warning', icon: RotateCcw },
  drafted: { tone: 'info', icon: PenLine },
  draft: { tone: 'info', icon: PenLine },
  planned: { tone: 'neutral', icon: PenLine },
  overridden: { tone: 'neutral', icon: Flag },
  unverified: { tone: 'neutral', icon: CircleHelp },
  untraced: { tone: 'neutral', icon: Ban },
  reported: { tone: 'neutral', icon: CheckCircle2 },
  running: { tone: 'neutral', icon: Loader },
}

const spec = computed(() => MAP[props.status] ?? { tone: 'neutral', icon: CircleHelp })
const text = computed(() => props.label ?? t.status[props.status] ?? props.status.replace(/_/g, ' '))
// a given title wins; otherwise the glossary definition of the status, so a hover explains stale, what-if, superseded…
const hint = computed(() => props.title ?? (STATUS_TERM[props.status] ? GLOSSARY[STATUS_TERM[props.status]] : undefined))
</script>

<template>
  <span v-if="plain" class="status-text" :title="hint" :data-status="status">
    <component :is="spec.icon" aria-hidden="true" />{{ text }}
  </span>
  <span v-else class="badge" :class="`tone-${spec.tone}`" :title="hint" :data-status="status">
    <component :is="spec.icon" aria-hidden="true" />{{ text }}
  </span>
</template>
