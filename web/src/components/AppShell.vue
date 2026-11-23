<script setup lang="ts">
// ST / AppShell: ST / TopBar (switcher, breadcrumb, search, help) over ST / Sidebar and the content area; the evidence
// panel (420 px) is a drawer that slides in over the right of the content, below the top bar. The page layout does not
// change; the drawer is not modal: numbers on the page stay clickable and switch it; a click anywhere else outside it
// (not in a popover, dialog, tooltip or toast above it, and not the end of a text selection) closes it, as do Esc and
// its close button. The help drawer (HelpDrawer) uses the same place.
//
// Navigation: the sidebar groups the pages by workflow stage (lib/guide.ts STAGES) with a counter of waiting work in
// the current scope (useNavBadges); it collapses to icons ([ key, the button at its foot, or automatically on narrow
// windows). Keyboard: Ctrl+K or / search, ? help, g then a letter goes to a page. The content area remembers its
// scroll position per URL, so going back to a list returns to where you were; a new page starts at the top.
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  LayoutDashboard, FileText, Hash, AlertCircle, Calculator, Inbox, FilePenLine, MessageSquare, ShieldCheck, Settings,
  LogOut, ChevronRight, ScrollText, PanelLeftClose, PanelLeftOpen,
} from 'lucide-vue-next'
import ProjectSwitcher from './ProjectSwitcher.vue'
import TopSearch from './TopSearch.vue'
import HelpButton from './HelpButton.vue'
import HelpDrawer from './HelpDrawer.vue'
import PageTip from './PageTip.vue'
import EvidencePanel from './EvidencePanel.vue'
import { useSession } from '@/stores/session'
import { useUi } from '@/stores/ui'
import { useEvidence } from '@/composables/useEvidence'
import { useNavBadges } from '@/composables/useNavBadges'
import { crumbs } from '@/composables/useCrumbs'
import { GO_KEYS, SECTION, STAGES } from '@/lib/guide'
import { addRecent, loadRecent, recentKind } from '@/lib/recent'
import { t } from '@/strings'

const session = useSession()
const ui = useUi()
const router = useRouter()
const route = useRoute()
const evidence = useEvidence()
const badges = useNavBadges()
// layers above the drawer: clicks there belong to them, not to the page behind the drawer
const ABOVE = '.evidence, .help-drawer, .audit-pop, .st-scrim, .scrim, .toasts, .cite-tip, [role="dialog"]'
function onDocumentClick(e: MouseEvent) {
  if (!evidence.marker.value || evidence.openedSince(e.timeStamp)) return
  const target = e.target as Element | null
  if (!target?.isConnected || target.closest(ABOVE)) return     // removed by its own handler, or in a layer above
  if (window.getSelection()?.toString()) return                  // the end of selecting text on the page
  evidence.close()
}

// no "Projects" item: the all-projects overview lists every project and a selected project's overview is its
// page; "Manage projects…" in the switcher opens the All-projects overview. The groups follow the workflow (STAGES):
// the documents, the facts read from them and their data issues; the calculations on those facts and the requests for
// their missing inputs; the claims, then the narratives that use the figures and approved claims; chat last, for
// questions at any step
const ICONS: Record<string, unknown> = {
  overview: LayoutDashboard, documents: FileText, facts: Hash, issues: AlertCircle, calcs: Calculator, requests: Inbox,
  claims: ShieldCheck, narratives: FilePenLine, chat: MessageSquare,
}
const label = (name: string) => (t.nav as Record<string, string>)[name] ?? name
const groups = STAGES.map(s => ({ key: s.key, label: s.label, blurb: s.blurb, items: s.pages.map(name => ({ name, label: label(name), icon: ICONS[name] })) }))
const current = computed(() => SECTION[String(route.name)] ?? '')

// collapsed: chosen, or forced on narrow windows (the content keeps at least ~760 px)
const narrow = ref(false)
let mq: MediaQueryList | undefined
const onMq = () => { narrow.value = !!mq?.matches }
const collapsed = computed(() => ui.sidebarCollapsed || narrow.value)
function toggleSidebar() { if (narrow.value) return; ui.sidebarCollapsed = !ui.sidebarCollapsed }

async function logout() { await session.logout(); router.push({ name: 'login' }) }

// -- keyboard shortcuts (lib/guide.ts SHORTCUTS) -----------------------------------------------------------------
const search = ref<InstanceType<typeof TopSearch>>()
let gPressed = 0
function typing(e: KeyboardEvent) {
  const el = e.target as HTMLElement | null
  return !!el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
}
function onKey(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); search.value?.focus(); return }
  if (e.ctrlKey || e.metaKey || e.altKey || typing(e) || document.querySelector('.st-scrim, .scrim')) return
  if (e.key === '/') { e.preventDefault(); search.value?.focus() }
  else if (e.key === '?') { e.preventDefault(); if (ui.helpOpen) ui.helpOpen = false; else ui.openHelp('page') }
  else if (e.key === '[') { toggleSidebar() }
  else if (e.key === 'Escape' && ui.helpOpen) { ui.helpOpen = false }
  else if (e.key === 'g') { gPressed = e.timeStamp }
  else if (gPressed && e.timeStamp - gPressed < 1200 && GO_KEYS[e.key]) { gPressed = 0; router.push({ name: GO_KEYS[e.key] }) }
  else gPressed = 0
}

// -- scroll position of the content per URL ---------------------------------------------------------------------
const main = ref<HTMLElement>()
const positions = new Map<string, number>()
const stopBefore = router.beforeEach((to, from) => {
  if (main.value && to.path !== from.path) positions.set(from.fullPath, main.value.scrollTop)
})
const stopAfter = router.afterEach((to, from, failure) => {
  if (failure || !main.value || to.path === from.path) return
  const y = positions.get(to.fullPath) ?? 0
  const el = main.value
  el.scrollTop = 0
  if (!y) return
  // the list renders after its (usually cached) query; try for a moment until the content is tall enough
  let tries = 0
  const step = () => {
    if (el.scrollHeight - el.clientHeight >= y || tries++ > 30) { el.scrollTop = y; return }
    requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
})

// -- recently opened items for the search box: the detail page's title is its last breadcrumb ---------------------
watch(() => session.user?.id, id => { if (id) loadRecent(id) }, { immediate: true })
watch([() => route.fullPath, crumbs], () => {
  const kind = recentKind(String(route.name), typeof route.query.project === 'string', !!route.params.id)
  const last = crumbs.value[crumbs.value.length - 1]?.label
  if (!kind || !last || !session.user) return
  const query = { ...route.query }
  delete query.project
  for (const k of ['tab', 'issue', 'claim', 'new', 'request']) delete query[k]
  const path = router.resolve({ path: route.path, query: kind === 'project' ? { project: route.query.project } : query }).fullPath
  addRecent(session.user.id, { kind, label: last, path })
})

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  document.addEventListener('keydown', onKey)
  mq = window.matchMedia?.('(max-width: 1100px)')
  onMq()
  mq?.addEventListener('change', onMq)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
  document.removeEventListener('keydown', onKey)
  mq?.removeEventListener('change', onMq)
  stopBefore(); stopAfter()
})
</script>

<template>
  <div class="shell" :class="{ collapsed }">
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
      <TopSearch ref="search" />
      <HelpButton />
    </header>

    <aside class="sidebar" :aria-label="collapsed ? 'Main navigation (collapsed)' : undefined">
      <div class="brand">
        <div class="logo" aria-hidden="true" />
        <div v-if="!collapsed" class="brand-text">
          <div class="label">{{ t.app }}</div>
          <div class="caption">{{ session.profile?.company }}</div>
        </div>
      </div>
      <nav class="nav" aria-label="Main">
        <RouterLink :to="{ name: 'overview' }" class="nav-item" :class="{ active: current === 'overview' }"
          :aria-current="current === 'overview' ? 'page' : undefined" :title="collapsed ? label('overview') : undefined">
          <LayoutDashboard class="ico" aria-hidden="true" /><span class="nav-label">{{ label('overview') }}</span>
        </RouterLink>
        <div v-for="g in groups" :key="g.key" class="group" role="group" :aria-labelledby="`nav-group-${g.key}`">
          <div :id="`nav-group-${g.key}`" class="group-label" :title="g.blurb">{{ g.label }}</div>
          <RouterLink v-for="n in g.items" :key="n.name" :to="{ name: n.name }" class="nav-item"
            :class="{ active: current === n.name }" :aria-current="current === n.name ? 'page' : undefined"
            :title="collapsed ? [n.label, badges[n.name]?.title].filter(Boolean).join(' · ') : badges[n.name]?.title"
            :data-testid="`nav-${n.name}`">
            <component :is="n.icon" class="ico" aria-hidden="true" /><span class="nav-label">{{ n.label }}</span>
            <span v-if="badges[n.name]" class="nav-badge" :class="`b-${n.name}`" :data-testid="`badge-${n.name}`">
              <span aria-hidden="true">{{ badges[n.name]!.count > 99 ? '99+' : badges[n.name]!.count }}</span>
              <span class="sr-only">, {{ badges[n.name]!.title }}</span>
            </span>
          </RouterLink>
        </div>
      </nav>
      <div class="spacer" />
      <RouterLink :to="{ name: 'audit' }" class="nav-item" :class="{ active: current === 'audit' }"
        :aria-current="current === 'audit' ? 'page' : undefined" :title="collapsed ? 'Audit log' : undefined" data-testid="nav-audit">
        <ScrollText class="ico" aria-hidden="true" /><span class="nav-label">Audit log</span>
      </RouterLink>
      <RouterLink :to="{ name: 'settings' }" class="nav-item" :class="{ active: current === 'settings' }"
        :aria-current="current === 'settings' ? 'page' : undefined" :title="collapsed ? t.nav.settings : undefined">
        <Settings class="ico" aria-hidden="true" /><span class="nav-label">{{ t.nav.settings }}</span>
      </RouterLink>
      <button v-if="!narrow" type="button" class="nav-item collapse-btn" :aria-expanded="!collapsed" aria-keyshortcuts="["
        :title="collapsed ? 'Expand sidebar ([)' : 'Collapse sidebar ([)'" data-testid="sidebar-toggle" @click="toggleSidebar">
        <component :is="collapsed ? PanelLeftOpen : PanelLeftClose" class="ico" aria-hidden="true" />
        <span class="nav-label">Collapse</span>
      </button>
      <div class="side-divider" />
      <div class="user">
        <div class="avatar" aria-hidden="true" :title="collapsed ? `${session.user?.name} · ${t.roles[session.user?.role ?? '']}` : undefined">{{ session.initials }}</div>
        <div v-if="!collapsed" class="who">
          <div class="label" data-testid="user-name">{{ session.user?.name }}</div>
          <div class="caption">{{ t.roles[session.user?.role ?? ''] }}</div>
        </div>
        <span v-else class="sr-only" data-testid="user-name">{{ session.user?.name }}</span>
        <button v-if="!collapsed" class="icon-btn logout" :title="t.common.signOut" :aria-label="t.common.signOut" @click="logout">
          <LogOut />
        </button>
      </div>
      <button v-if="collapsed" class="icon-btn logout solo" :title="t.common.signOut" :aria-label="t.common.signOut" @click="logout"><LogOut /></button>
    </aside>

    <main ref="main" class="main">
      <PageTip />
      <slot />
    </main>
    <Transition name="drawer">
      <EvidencePanel v-if="evidence.marker.value" class="evidence" :marker="evidence.marker.value" />
    </Transition>
    <HelpDrawer />
  </div>
</template>

<style scoped>
.shell {
  height: 100%; display: grid;
  grid-template-columns: var(--size-sidebar) minmax(0, 1fr);
  grid-template-rows: var(--size-topbar) minmax(0, 1fr);
  grid-template-areas: 'top top' 'side main';
}
.shell.collapsed { grid-template-columns: 60px minmax(0, 1fr); }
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
  background: var(--bg-surface); border-right: 1px solid var(--border-subtle); overflow-y: auto; overflow-x: hidden;
}
.brand { display: flex; gap: var(--space-2); align-items: center; padding: var(--space-2); margin-bottom: var(--space-2); }
.brand-text { min-width: 0; }
.logo { width: 24px; height: 24px; border-radius: var(--radius-sm); background: var(--action-primary); flex: none; }
.nav { display: flex; flex-direction: column; gap: var(--space-1); }
.group { display: flex; flex-direction: column; gap: 2px; margin-top: var(--space-2); }
/* stage label: caption, uppercase, tertiary, aligned with the item labels */
.group-label {
  padding: 0 var(--space-3); height: 20px; display: flex; align-items: center; cursor: default;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); letter-spacing: 0.04em; text-transform: uppercase; color: var(--text-tertiary);
}
/* ST / NavItem: 200 × 36, padding 0 12, gap 10, 18 px icon; hover bg.muted; active bg.selected + text.link semibold */
.nav-item {
  display: flex; align-items: center; gap: 10px; height: 36px; padding: 0 var(--space-3); flex: none;
  color: var(--text-primary); border-radius: var(--radius-sm); text-decoration: none; position: relative;
  font: inherit; background: none; border: 0; cursor: pointer; text-align: left; width: 100%;
}
.nav-item:hover { background: var(--bg-muted); text-decoration: none; }
.nav-item:focus-visible { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
.nav-item.active { background: var(--bg-selected); color: var(--text-link); font-weight: var(--font-weight-semibold); }
.nav-label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ico { width: 18px; height: 18px; flex: none; }
/* waiting-work counter: a pill at the right of the item; warning tone for issues and stale calculations */
.nav-badge {
  min-width: 20px; height: 18px; padding: 0 6px; border-radius: 999px; display: inline-grid; place-items: center; flex: none;
  font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); line-height: 1;
  background: var(--status-info-bg); color: var(--status-info-fg);
}
.nav-badge.b-issues, .nav-badge.b-calcs { background: var(--status-warning-bg); color: var(--status-warning-fg); }
.collapse-btn { color: var(--text-secondary); }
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
.logout.solo { align-self: center; }

/* collapsed: icons only (labels stay for screen readers), stage labels become thin dividers, badges become dots */
.collapsed .sidebar { padding: var(--space-3) var(--space-2); align-items: stretch; }
.collapsed .brand { justify-content: center; padding: var(--space-2) 0; }
.collapsed .nav-item { justify-content: center; padding: 0; gap: 0; }
.collapsed .nav-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.collapsed .group-label { height: 1px; padding: 0; margin: var(--space-1) var(--space-2); background: var(--border-subtle); color: transparent; overflow: hidden; }
.collapsed .nav-badge { position: absolute; top: 4px; right: 6px; min-width: 0; width: 8px; height: 8px; padding: 0; font-size: 0; background: var(--status-info-fg); }
.collapsed .nav-badge.b-issues, .collapsed .nav-badge.b-calcs { background: var(--status-warning-fg); }
.collapsed .nav-badge > span[aria-hidden] { display: none; }
.collapsed .user { justify-content: center; padding: var(--space-2) 0; }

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
@media (max-width: 900px) { .topbar :deep(.top-search) { width: 200px; } }
</style>
