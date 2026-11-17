<script setup lang="ts">
// Settings (plan 3.9): workspace, users and roles, calculation modules, models and the audit log. Profile editing
// (source rules, plausibility ranges, lexicon) needs a profile write path in the API and is shown read-only for now.
import { useQuery } from '@tanstack/vue-query'
import { ScrollText, Check } from 'lucide-vue-next'
import { get } from '@/api/client'
import type { User } from '@/api/types'
import { useCrumbs } from '@/composables/useCrumbs'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { t } from '@/strings'

useCrumbs([{ label: t.nav.settings }])
const session = useSession()
const ui = useUi()
const users = useQuery({ queryKey: ['demo-users'], queryFn: () => get<User[]>('/auth/users'), staleTime: Infinity })
const models = useQuery({ queryKey: ['models'], queryFn: () => get<{ models: string[]; default: string; error?: string }>('/models') })
const ROLES = ['analyst', 'head', 'engineer', 'sales', 'auditor', 'admin'] as const
const MATRIX: [string, string[]][] = [
  ['Read everything in the workspace', [...ROLES]],
  ['Upload documents', ['analyst', 'head', 'engineer', 'admin']],
  ['Override facts, resolve issues', ['analyst', 'head']],
  ['Create and edit projects, change memberships', ['analyst', 'head', 'engineer', 'sales', 'admin']],
  ['Set project assumptions', ['analyst', 'head', 'sales']],
  ['Create narratives', ['analyst', 'head', 'engineer', 'sales']],
  ['Chat', ['analyst', 'head', 'engineer', 'sales', 'auditor']],
  ['Approve narratives, decide claims', ['head']],
  ['Edit profile, users, models', ['admin']],
]
</script>

<template>
  <div class="page">
    <div class="page-header"><div><h1>{{ t.nav.settings }}</h1><div class="sub">Workspace configuration. Values come from the company profile.</div></div>
      <RouterLink class="btn" :to="{ name: 'audit' }"><ScrollText class="ico" />Audit log</RouterLink></div>

    <div class="grid">
      <section class="panel panel-pad">
        <h2>Workspace</h2>
        <dl class="kv">
          <dt>Company</dt><dd>{{ session.profile?.company }}</dd>
          <dt>Reporting year</dt><dd>{{ session.profile?.reporting_year }}</dd>
          <dt>Language</dt><dd>English</dd>
          <dt>Entity types</dt><dd>{{ session.profile?.entity_types.join(', ') }}</dd>
          <dt>Project kinds</dt><dd>{{ session.profile?.project_kinds?.join(', ') }}</dd>
        </dl>
      </section>

      <!-- the theme switch lives here: the design's sidebar user block has only the sign-out button -->
      <section class="panel panel-pad">
        <h2>Appearance</h2>
        <p class="caption">Colours follow the Light and Dark modes of the design tokens. Stored in this browser.</p>
        <div class="tabs theme" role="tablist" aria-label="Theme">
          <button role="tab" :aria-selected="ui.theme === 'light'" data-testid="theme-light" @click="ui.theme = 'light'">{{ t.common.light }}</button>
          <button role="tab" :aria-selected="ui.theme === 'dark'" data-testid="theme-dark" @click="ui.theme = 'dark'">{{ t.common.dark }}</button>
        </div>
      </section>

      <section class="panel panel-pad">
        <h2>Models</h2>
        <p class="caption">Local models only (Ollama). There is no cloud model option.</p>
        <div v-if="models.data.value?.error" class="badge tone-warning err">{{ models.data.value.error }}</div>
        <dl class="kv"><dt>Chat model</dt><dd class="mono">{{ models.data.value?.default ?? '…' }}</dd>
          <dt>Available</dt><dd class="mono">{{ models.data.value?.models.join(', ') }}</dd></dl>
      </section>

      <section class="panel panel-pad wide">
        <h2>Users and roles</h2>
        <p class="caption">Demo accounts from config/demo_users.yaml. Permissions are enforced by the server.</p>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>Permission</th><th v-for="r in ROLES" :key="r" class="c">{{ t.roles[r] }}</th></tr></thead>
            <tbody>
              <tr v-for="[label, roles] in MATRIX" :key="label"><td>{{ label }}</td>
                <td v-for="r in ROLES" :key="r" class="c"><Check v-if="roles.includes(r)" class="ico ok" :aria-label="`${r}: yes`" /><span v-else class="sr-only">{{ r }}: no</span></td></tr>
            </tbody>
          </table>
        </div>
        <div class="users"><span v-for="u in users.data.value ?? []" :key="u.id" class="chip">{{ u.name }} · {{ u.role }}</span></div>
      </section>

      <section class="panel panel-pad wide">
        <h2>Calculation modules</h2>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>Module</th><th>Parameters</th><th>Used by the chat planner</th></tr></thead>
            <tbody><tr v-for="(m, k) in session.profile?.calc_modules ?? {}" :key="k">
              <td class="mono">{{ k }}</td>
              <td class="caption">{{ Object.entries(m.params).map(([p, s]) => `${p}${s.choices ? ` (${s.choices.join('/')})` : s.entity_type ? ` (${s.entity_type}${s.list ? ' list' : ''})` : ''}`).join(' · ') }}</td>
              <td>{{ m.planner ? 'yes' : 'no' }}</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="panel panel-pad wide">
        <h2>Company profile</h2>
        <p class="muted">Source rules, plausibility ranges, entity aliases, document types, project definitions and the writer lexicon are maintained in the profile files (profiles/&lt;company&gt;/). Editing them here, with validation and an impact preview, needs a profile write path in the API, which does not exist yet.</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ico { width: 16px; height: 16px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); }
.wide { grid-column: 1 / -1; }
@media (max-width: 1100px) { .grid { grid-template-columns: 1fr; } }
h2 { margin-bottom: var(--space-2); }
.kv { display: grid; grid-template-columns: 140px 1fr; gap: var(--space-1) var(--space-3); margin: 0; }
.kv dt { color: var(--text-tertiary); }
.kv dd { margin: 0; }
.c { text-align: center; }
.ok { color: var(--status-success-fg); }
.users { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-3); }
.err { height: auto; padding: var(--space-2); white-space: normal; margin-bottom: var(--space-2); }
</style>
