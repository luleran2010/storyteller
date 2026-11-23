<script setup lang="ts">
// ST / AppShell: ST / TopBar (switcher, breadcrumb, search, help) over ST / Sidebar and the content area; the evidence
// panel (420 px) is a drawer that slides in over the right of the content, below the top bar. The page layout does not
// change; the drawer is not modal: numbers on the page stay clickable and switch it; a click anywhere else outside it
// (not in a popover, dialog, tooltip or toast above it, and not the end of a text selection) closes it, as do Esc and
// its close button.
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import {
  LayoutDashboard, FileText, Hash, AlertCircle, Calculator, Inbox, FilePenLine, MessageSquare, ShieldCheck, Settings,
  LogOut, ChevronRight,
} from 'lucide-vue-next'
import ProjectSwitcher from './ProjectSwitcher.vue'
import TopSearch from './TopSearch.vue'
import HelpButton from './HelpButton.vue'
import EvidencePanel from './EvidencePanel.vue'
import { useSession } from '@/stores/session'
import { useEvidence } from '@/composables/useEvidence'
import { crumbs } from '@/composables/useCrumbs'
import { t } from '@/strings'

const session = useSession()
const router = useRouter()
const evidence = useEvidence()
// layers above the drawer: clicks there belong to them, not to the page behind the drawer
const ABOVE = '.evidence, .audit-pop, .st-scrim, .scrim, .toasts, .cite-tip, [role="dialog"]'
function onDocumentClick(e: MouseEvent) {
  if (!evidence.marker.value || evidence.openedSince(e.timeStamp)) return
  const target = e.target as Element | null
  if (!target?.isConnected || target.closest(ABOVE)) return     // removed by its own handler, or in a layer above
  if (window.getSelection()?.toString()) return                  // the end of selecting text on the page
  evidence.close()
}
onMounted(() => document.addEventListener('click', onDocumentClick))
onBeforeUnmount(() => document.removeEventListener('click', onDocumentClick))

// no "Projects" item: the all-projects overview lists every project and a selected project's overview is its
// page; "Manage projects…" in the switcher opens the All-projects overview. The items follow the workflow: the
// documents, the facts read from them and their data issues; the calculations on those facts and the requests for
// their missing inputs; the claims, then the narratives that use the figures and approved claims; chat last, for
// questions at any step
const nav = [
  { name: 'overview', label: t.nav.overview, icon: LayoutDashboard },
  { name: 'documents', label: t.nav.documents, icon: FileText },
  { name: 'facts', label: t.nav.facts, icon: Hash },
  { name: 'issues', label: t.nav.issues, icon: AlertCircle },
  { name: 'calcs', label: t.nav.calcs, icon: Calculator },
  { name: 'requests', label: t.nav.requests, icon: Inbox },
  { name: 'claims', label: t.nav.claims, icon: ShieldCheck },
  { name: 'narratives', label: t.nav.narratives, icon: FilePenLine },
  { name: 'chat', label: t.nav.chat, icon: MessageSquare },
]
const sections: Record<string, string> = {
  overview: 'overview', project: 'overview', documents: 'documents', document: 'documents', facts: 'facts',
  issues: 'issues', calcs: 'calcs', calc: 'calcs', requests: 'requests', narratives: 'narratives', narrative: 'narratives', chat: 'chat',
  claims: 'claims', settings: 'settings',
}
const current = computed(() => sections[String(router.currentRoute.value.name)] ?? '')

async function logout() { await session.logout(); router.push({ name: 'login' }) }
</script>

<template>
  <div class="shell">
    <header class="topbar">
      <!-- plan 0 rule 6: the project scope is always visible in the switcher (stack icon = all, briefcase = project) -->
      <ProjectSwitcher />
      <nav class="crumbs" aria-label="Breadcrumb">
        <template v-for="(c, i) in crumbs" :key="i">
          <ChevronRight v-if="i > 0" class="sep" aria-hidden="true" />
          <RouterLink v-if="c.to && i < crumbs.length - 1" :to="c.to">{{ c.label }}</RouterLink>
          <span v-else :class="{ last: i === crumbs.length - 1 }">{{ c.label }}</span>
        </template>
      </nav>
      <div class="spacer" />
      <TopSearch />
      <HelpButton />
    </header>

    <aside class="sidebar">
      <div class="brand">
        <div class="logo" aria-hidden="true" />
        <div class="brand-text">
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
      <RouterLink :to="{ name: 'settings' }" class="nav-item" :class="{ active: current === 'settings' }"
        :aria-current="current === 'settings' ? 'page' : undefined">
        <Settings class="ico" aria-hidden="true" />{{ t.nav.settings }}
      </RouterLink>
      <div class="side-divider" />
      <div class="user">
        <div class="avatar" aria-hidden="true">{{ session.initials }}</div>
        <div class="who">
          <div class="label" data-testid="user-name">{{ session.user?.name }}</div>
          <div class="caption">{{ t.roles[session.user?.role ?? ''] }}</div>
        </div>
        <button class="icon-btn logout" :title="t.common.signOut" :aria-label="t.common.signOut" @click="logout">
          <LogOut />
        </button>
      </div>
    </aside>

    <main class="main"><slot /></main>
    <Transition name="drawer">
      <EvidencePanel v-if="evidence.marker.value" class="evidence" :marker="evidence.marker.value" />
    </Transition>
  </div>
</template>

<style scoped>
.shell {
  height: 100%; display: grid;
  grid-template-columns: var(--size-sidebar) minmax(0, 1fr);
  grid-template-rows: var(--size-topbar) minmax(0, 1fr);
  grid-template-areas: 'top top' 'side main';
}
/* ST / TopBar: 56 px, bg.surface, padding 0 16, gap 16, bottom edge border.subtle */
.topbar {
  grid-area: top; display: flex; align-items: center; gap: var(--space-4); padding: 0 var(--space-4);
  background: var(--bg-surface); border-bottom: 1px solid var(--border-subtle); min-width: 0;
}
/* breadcrumb: gap 6; crumbs body text.secondary, last crumb label text.primary */
.crumbs { display: flex; align-items: center; gap: 6px; color: var(--text-secondary); min-width: 0; overflow: hidden; white-space: nowrap; }
.crumbs a { color: var(--text-secondary); }
.crumbs .last { color: var(--text-primary); font-weight: var(--font-weight-semibold); overflow: hidden; text-overflow: ellipsis; }
.sep { width: 14px; height: 14px; flex: none; }
.spacer { flex: 1; }
/* ST / Sidebar: 224 px, bg.surface, padding 12, gap 4, right edge border.subtle */
.sidebar {
  grid-area: side; display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3);
  background: var(--bg-surface); border-right: 1px solid var(--border-subtle); overflow-y: auto;
}
.brand { display: flex; gap: var(--space-2); align-items: center; padding: var(--space-2); margin-bottom: var(--space-3); }
.brand-text { min-width: 0; }
.logo { width: 24px; height: 24px; border-radius: var(--radius-sm); background: var(--action-primary); flex: none; }
.nav { display: flex; flex-direction: column; gap: var(--space-1); }
/* ST / NavItem: 200 × 36, padding 0 12, gap 10, 18 px icon; hover bg.muted; active bg.selected + text.link semibold */
.nav-item {
  display: flex; align-items: center; gap: 10px; height: 36px; padding: 0 var(--space-3);
  color: var(--text-primary); border-radius: var(--radius-sm); text-decoration: none;
}
.nav-item:hover { background: var(--bg-muted); text-decoration: none; }
.nav-item:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
.nav-item.active { background: var(--bg-selected); color: var(--text-link); font-weight: var(--font-weight-semibold); }
.ico { width: 18px; height: 18px; flex: none; }
.side-divider { height: 1px; background: var(--border-subtle); flex: none; }
/* user: padding 8, gap 8; avatar 28 status.info; name label, role caption; logout icon */
.user { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2); }
.avatar {
  width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; flex: none;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); background: var(--status-info-bg); color: var(--status-info-fg);
}
.who { flex: 1; min-width: 0; }
.who .label, .who .caption { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.logout { width: 28px; height: 28px; }
/* position: relative makes the scrolling area the containing block of absolutely positioned content (the sr-only
   labels in long lists); otherwise those are placed against the page and give the document a second scrollbar */
.main { grid-area: main; overflow: auto; min-width: 0; position: relative; }
/* evidence drawer: over the content (z 90: above page menus, below toasts 100, dialogs 150 and reason popovers 160) */
.evidence {
  position: fixed; top: calc(var(--size-topbar) + env(safe-area-inset-top, 0px)); right: 0; bottom: 0; z-index: 90;
  width: min(var(--size-evidence-panel), 100vw); box-shadow: -8px 0 24px rgb(0 0 0 / 0.16);
}
.drawer-enter-active, .drawer-leave-active { transition: transform 0.18s ease-out; }
.drawer-enter-from, .drawer-leave-to { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) { .drawer-enter-active, .drawer-leave-active { transition: none; } }
</style>
