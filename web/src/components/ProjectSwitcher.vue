<script setup lang="ts">
// ST / ProjectSwitcher (plan 4.3): "All projects" or one active project, recent first; stored as ?project= in the URL.
// closed-all: stack icon + "All projects"; closed-project: briefcase + name over "Kind · period" (info colours);
// open: menu with sub lines, groups "Recent" and "All active projects", and "Manage projects…".
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChevronDown, ChevronUp, Layers, Briefcase, Settings } from 'lucide-vue-next'
import { useScope } from '@/composables/useScope'
import type { Project } from '@/api/types'
import { t } from '@/strings'

const router = useRouter()
const { projectId, project, projects, setProject, recent } = useScope()
const open = ref(false)
const root = ref<HTMLElement>()
const list = ref<HTMLElement>()

const active = computed(() => (projects.data.value ?? []).filter(p => p.status !== 'archived'))
const recentProjects = computed(() => recent().map(id => active.value.find(p => p.id === id)).filter((p): p is Project => !!p).slice(0, 3))
const label = computed(() => project.value?.name ?? (projectId.value ? projectId.value : t.scope.all))

/** "Tender · 2026", "Customer project · 2025–2026" (kind from the profile's project kinds, period from the project). */
function sub(p: Project | null | undefined): string {
  if (!p) return ''
  const kind = (p.kind ?? '').replace(/_/g, ' ')
  const y1 = p.period_from?.slice(0, 4), y2 = p.period_to?.slice(0, 4)
  const period = y1 && y2 && y1 !== y2 ? `${y1}–${y2}` : (y1 ?? y2 ?? '')
  return [kind && kind[0].toUpperCase() + kind.slice(1), period].filter(Boolean).join(' · ')
}

function choose(id: string | null) { setProject(id); open.value = false }
// the project list (with its filters) is the All-projects overview
function manage() { open.value = false; router.push({ name: 'overview', query: { scope: 'all' } }) }
async function toggle() {
  open.value = !open.value
  if (open.value) { await nextTick(); list.value?.querySelector<HTMLElement>('[aria-selected="true"], button')?.focus() }
}
function onKey(e: KeyboardEvent) {
  if (!open.value) return
  if (e.key === 'Escape') { open.value = false; root.value?.querySelector<HTMLElement>('button')?.focus() }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    const items = [...(list.value?.querySelectorAll<HTMLElement>('button') ?? [])]
    const i = items.indexOf(document.activeElement as HTMLElement)
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
    e.preventDefault()
  }
}
function onDoc(e: MouseEvent) { if (!root.value?.contains(e.target as Node)) open.value = false }
onMounted(() => document.addEventListener('mousedown', onDoc))
onBeforeUnmount(() => document.removeEventListener('mousedown', onDoc))
</script>

<template>
  <div ref="root" class="switcher" @keydown="onKey">
    <button class="trigger" :class="{ scoped: !!projectId, open }" aria-haspopup="listbox" :aria-expanded="open"
      data-testid="project-switcher" @click="toggle">
      <component :is="projectId ? Briefcase : Layers" class="ico" aria-hidden="true" />
      <span class="text">
        <span class="name">{{ label }}</span>
        <span v-if="projectId && sub(project)" class="kind">{{ sub(project) }}</span>
      </span>
      <component :is="open ? ChevronUp : ChevronDown" class="ico" aria-hidden="true" />
    </button>
    <div v-if="open" ref="list" class="menu" role="listbox" aria-label="Project scope">
      <button role="option" :aria-selected="!projectId" @click="choose(null)">
        <Layers class="ico" aria-hidden="true" />
        <span class="opt"><span class="opt-label">{{ t.scope.all }}</span><span class="opt-sub">Company-wide lists</span></span>
      </button>
      <template v-if="recentProjects.length">
        <div class="group">{{ t.scope.recent }}</div>
        <button v-for="p in recentProjects" :key="'r' + p.id" role="option" :aria-selected="p.id === projectId"
          @click="choose(p.id)">
          <Briefcase class="ico" aria-hidden="true" />
          <span class="opt"><span class="opt-label">{{ p.name }}</span><span class="opt-sub">{{ sub(p) }}</span></span>
        </button>
      </template>
      <div class="group">{{ t.scope.active }}</div>
      <button v-for="p in active" :key="p.id" role="option" :aria-selected="p.id === projectId" @click="choose(p.id)">
        <Briefcase class="ico" aria-hidden="true" />
        <span class="opt"><span class="opt-label">{{ p.name }}</span><span class="opt-sub">{{ sub(p) }}</span></span>
      </button>
      <div class="menu-divider" />
      <button class="manage" @click="manage"><Settings class="ico" aria-hidden="true" />Manage projects…</button>
    </div>
  </div>
</template>

<style scoped>
.switcher { position: relative; width: 240px; flex: none; }
/* 240 × 36, radius 4, padding 0 10, gap 8; closed-all bg.surface + border.default; closed-project status.info */
.trigger {
  width: 100%; height: 36px; display: flex; align-items: center; gap: var(--space-2); padding: 0 10px;
  font: inherit; color: var(--text-primary); background: var(--bg-surface);
  border: 1px solid var(--border-default); border-radius: var(--radius-sm); cursor: pointer;
}
.trigger.scoped { border-color: var(--status-info-border); background: var(--status-info-bg); color: var(--status-info-fg); }
.trigger.open { outline: var(--border-width-focus) solid var(--focus-ring); outline-offset: -2px; }
.text { flex: 1; min-width: 0; display: flex; flex-direction: column; text-align: left; }
.name { font-weight: var(--font-weight-semibold); line-height: 20px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kind { font-size: var(--font-size-xs); line-height: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trigger.scoped .name { line-height: 18px; }
.trigger.scoped .kind { line-height: 14px; }
.ico { width: 16px; height: 16px; flex: none; }
/* menu: 280 wide, radius 8, padding 4, shadow 0 4 16 / 16 % */
.menu {
  position: absolute; top: 40px; left: 0; z-index: 50; width: 280px; max-height: 480px; overflow: auto;
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md);
  box-shadow: 0 4px 16px rgb(0 0 0 / 0.16); padding: var(--space-1);
}
/* option: 44 px, padding 0 8, gap 8, radius 4; selected bg.selected */
.menu button {
  display: flex; width: 100%; min-height: 44px; align-items: center; gap: var(--space-2); padding: 0 var(--space-2); font: inherit;
  color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); text-align: left; cursor: pointer;
}
.menu button[aria-selected='true'] { background: var(--bg-selected); }
.menu button:hover, .menu button:focus-visible { background: var(--bg-muted); outline: none; }
.menu button[aria-selected='true']:hover { background: var(--bg-selected); }
.opt { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.opt-label { font-weight: var(--font-weight-semibold); line-height: 20px; }
.opt-sub { font-size: var(--font-size-xs); line-height: 16px; color: var(--text-tertiary); }
.group { padding: 6px var(--space-2); font-size: var(--font-size-xs); line-height: 16px; font-weight: var(--font-weight-semibold); color: var(--text-tertiary); }
.menu-divider { height: 1px; background: var(--border-subtle); margin: 0; }
.menu .manage { min-height: 36px; color: var(--text-link); }
</style>
