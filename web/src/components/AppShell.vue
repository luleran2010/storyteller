<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  LayoutGrid, Briefcase, FileText, AlertCircle, Calculator, FilePenLine, MessageCircle, ShieldCheck, Settings,
  LogOut, ChevronRight, Moon, Sun, Building2,
} from 'lucide-vue-next'
import ProjectSwitcher from './ProjectSwitcher.vue'
import EvidencePanel from './EvidencePanel.vue'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { useScope } from '@/composables/useScope'
import { useEvidence } from '@/composables/useEvidence'
import { crumbs } from '@/composables/useCrumbs'
import { t } from '@/strings'

const session = useSession()
const ui = useUi()
const router = useRouter()
const { projectId, project } = useScope()
const evidence = useEvidence()

const nav = [
  { name: 'overview', label: t.nav.overview, icon: LayoutGrid },
  { name: 'projects', label: t.nav.projects, icon: Briefcase },
  { name: 'documents', label: t.nav.documents, icon: FileText },
  { name: 'issues', label: t.nav.issues, icon: AlertCircle },
  { name: 'calcs', label: t.nav.calcs, icon: Calculator },
  { name: 'narratives', label: t.nav.narratives, icon: FilePenLine },
  { name: 'chat', label: t.nav.chat, icon: MessageCircle },
  { name: 'claims', label: t.nav.claims, icon: ShieldCheck },
]
const sections: Record<string, string> = {
  overview: 'overview', projects: 'projects', project: 'projects', documents: 'documents', document: 'documents',
  issues: 'issues', calcs: 'calcs', calc: 'calcs', narratives: 'narratives', narrative: 'narratives', chat: 'chat',
  claims: 'claims', settings: 'settings',
}
const current = computed(() => sections[String(router.currentRoute.value.name)] ?? '')

async function logout() { await session.logout(); router.push({ name: 'login' }) }
</script>

<template>
  <div class="shell" :class="{ 'with-evidence': !!evidence.marker.value }">
    <header class="topbar">
      <ProjectSwitcher />
      <nav class="crumbs" aria-label="Breadcrumb">
        <template v-for="(c, i) in crumbs" :key="i">
          <ChevronRight v-if="i > 0" class="sep" aria-hidden="true" />
          <RouterLink v-if="c.to && i < crumbs.length - 1" :to="c.to">{{ c.label }}</RouterLink>
          <span v-else :class="{ last: i === crumbs.length - 1 }">{{ c.label }}</span>
        </template>
      </nav>
      <div class="spacer" />
      <!-- plan 0 rule 6: the project scope is always visible in the top bar -->
      <span v-if="projectId" class="badge tone-info scope-label" data-testid="scope-label">
        <Briefcase aria-hidden="true" />{{ t.scope.scopeIs(project?.name ?? projectId) }}
      </span>
      <span v-else class="badge tone-neutral scope-label" data-testid="scope-label">
        <Building2 aria-hidden="true" />{{ t.scope.company }}
      </span>
    </header>

    <aside class="sidebar">
      <div class="brand">
        <div class="logo" aria-hidden="true" />
        <div>
          <div class="label">{{ t.app }}</div>
          <div class="caption">{{ session.profile?.company }}</div>
        </div>
      </div>
      <nav class="nav" aria-label="Main">
        <RouterLink v-for="n in nav" :key="n.name" :to="{ name: n.name }" class="nav-item"
          :class="{ active: current === n.name }" :aria-current="current === n.name ? 'page' : undefined">
          <component :is="n.icon" class="ico" aria-hidden="true" />{{ n.label }}
        </RouterLink>
      </nav>
      <div class="spacer" />
      <RouterLink :to="{ name: 'settings' }" class="nav-item" :class="{ active: current === 'settings' }">
        <Settings class="ico" aria-hidden="true" />{{ t.nav.settings }}
      </RouterLink>
      <div class="user">
        <div class="avatar" aria-hidden="true">{{ session.initials }}</div>
        <div class="who">
          <div class="label" data-testid="user-name">{{ session.user?.name }}</div>
          <div class="caption">{{ t.roles[session.user?.role ?? ''] }}</div>
        </div>
        <button class="btn link icon" :title="t.common.theme" :aria-label="t.common.theme"
          @click="ui.theme = ui.theme === 'dark' ? 'light' : 'dark'">
          <Sun v-if="ui.theme === 'dark'" class="ico" /><Moon v-else class="ico" />
        </button>
        <button class="btn link icon" :title="t.common.signOut" :aria-label="t.common.signOut" @click="logout">
          <LogOut class="ico" />
        </button>
      </div>
    </aside>

    <main class="main"><slot /></main>
    <EvidencePanel v-if="evidence.marker.value" class="evidence" :marker="evidence.marker.value" />
  </div>
</template>

<style scoped>
.shell {
  height: 100%; display: grid;
  grid-template-columns: var(--size-sidebar) minmax(0, 1fr);
  grid-template-rows: var(--size-topbar) minmax(0, 1fr);
  grid-template-areas: 'top top' 'side main';
}
.shell.with-evidence { grid-template-columns: var(--size-sidebar) minmax(0, 1fr) var(--size-evidence-panel); grid-template-areas: 'top top top' 'side main ev'; }
.topbar {
  grid-area: top; display: flex; align-items: center; gap: var(--space-4); padding: 0 var(--space-4);
  background: var(--bg-surface); border-bottom: 1px solid var(--border-subtle);
}
.crumbs { display: flex; align-items: center; gap: var(--space-2); color: var(--text-secondary); min-width: 0; overflow: hidden; white-space: nowrap; }
.crumbs a { color: var(--text-secondary); }
.crumbs .last { color: var(--text-primary); font-weight: var(--font-weight-semibold); overflow: hidden; text-overflow: ellipsis; }
.sep { width: 14px; height: 14px; flex: none; }
.spacer { flex: 1; }
.scope-label { height: 24px; font-size: var(--font-size-xs); }
.sidebar {
  grid-area: side; display: flex; flex-direction: column; padding: var(--space-4) var(--space-3);
  background: var(--bg-surface); border-right: 1px solid var(--border-subtle); overflow-y: auto;
}
.brand { display: flex; gap: var(--space-3); align-items: center; padding: var(--space-1) var(--space-2) var(--space-4); }
.logo { width: 24px; height: 24px; border-radius: var(--radius-sm); background: var(--action-primary); }
.nav { display: flex; flex-direction: column; gap: 2px; }
.nav-item {
  display: flex; align-items: center; gap: var(--space-3); height: 36px; padding: 0 var(--space-3);
  color: var(--text-primary); border-radius: var(--radius-sm); text-decoration: none;
}
.nav-item:hover { background: var(--bg-muted); text-decoration: none; }
.nav-item.active { background: var(--bg-selected); color: var(--text-link); font-weight: var(--font-weight-semibold); }
.ico { width: 16px; height: 16px; flex: none; }
.user { display: flex; align-items: center; gap: var(--space-2); border-top: 1px solid var(--border-subtle); margin-top: var(--space-2); padding: var(--space-3) var(--space-1) 0; }
.avatar { width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; font-weight: 700; background: var(--action-subtle); color: var(--text-link); flex: none; }
.who { flex: 1; min-width: 0; }
.who .label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.main { grid-area: main; overflow: auto; min-width: 0; }
.evidence { grid-area: ev; }
</style>
