<script setup lang="ts">
// Top bar project switcher (plan 4.3): "All" or one active project, recent first; stored as ?project= in the URL.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { Check, ChevronDown, Layers, Briefcase } from 'lucide-vue-next'
import { useScope } from '@/composables/useScope'
import { t } from '@/strings'

const { projectId, project, projects, setProject, recent } = useScope()
const open = ref(false)
const root = ref<HTMLElement>()
const list = ref<HTMLElement>()

const active = computed(() => (projects.data.value ?? []).filter(p => p.status !== 'archived'))
const recentProjects = computed(() => recent().map(id => active.value.find(p => p.id === id)).filter(Boolean).slice(0, 3))
const label = computed(() => project.value?.name ?? (projectId.value ? projectId.value : t.scope.all))

function choose(id: string | null) { setProject(id); open.value = false }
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
    <button class="trigger" :class="{ scoped: !!projectId }" aria-haspopup="listbox" :aria-expanded="open"
      data-testid="project-switcher" @click="toggle">
      <component :is="projectId ? Briefcase : Layers" class="ico" aria-hidden="true" />
      <span class="name">{{ label }}</span>
      <ChevronDown class="ico" aria-hidden="true" />
    </button>
    <div v-if="open" ref="list" class="menu" role="listbox" aria-label="Project scope">
      <button role="option" :aria-selected="!projectId" @click="choose(null)">
        <Layers class="ico" /> <span class="grow">{{ t.scope.all }}</span><Check v-if="!projectId" class="ico" />
      </button>
      <template v-if="recentProjects.length">
        <div class="group">{{ t.scope.recent }}</div>
        <button v-for="p in recentProjects" :key="'r' + p!.id" role="option" :aria-selected="p!.id === projectId"
          @click="choose(p!.id)">
          <Briefcase class="ico" /><span class="grow">{{ p!.name }}</span><Check v-if="p!.id === projectId" class="ico" />
        </button>
      </template>
      <div class="group">{{ t.scope.active }}</div>
      <button v-for="p in active" :key="p.id" role="option" :aria-selected="p.id === projectId" @click="choose(p.id)">
        <Briefcase class="ico" />
        <span class="grow">{{ p.name }}<span class="caption kind">{{ (p.kind ?? '').replace(/_/g, ' ') }}</span></span>
        <Check v-if="p.id === projectId" class="ico" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.switcher { position: relative; width: 240px; }
.trigger {
  width: 100%; height: 36px; display: flex; align-items: center; gap: var(--space-2); padding: 0 var(--space-3);
  font: inherit; font-weight: var(--font-weight-semibold); color: var(--text-primary); background: var(--bg-surface);
  border: 1px solid var(--border-default); border-radius: var(--radius-sm); cursor: pointer;
}
.trigger.scoped { border-color: var(--status-info-border); background: var(--status-info-bg); color: var(--status-info-fg); }
.name { flex: 1; text-align: left; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ico { width: 16px; height: 16px; flex: none; }
.menu {
  position: absolute; top: 40px; left: 0; z-index: 50; width: 320px; max-height: 420px; overflow: auto;
  background: var(--bg-surface); border: 1px solid var(--border-default); border-radius: var(--radius-md);
  box-shadow: 0 8px 24px rgb(0 0 0 / 0.16); padding: var(--space-1);
}
.menu button {
  display: flex; width: 100%; align-items: center; gap: var(--space-2); padding: var(--space-2); font: inherit;
  color: var(--text-primary); background: none; border: 0; border-radius: var(--radius-sm); text-align: left; cursor: pointer;
}
.menu button:hover, .menu button:focus-visible { background: var(--bg-selected); outline: none; }
.menu .grow { flex: 1; display: flex; flex-direction: column; }
.kind { text-transform: capitalize; }
.group { padding: var(--space-2) var(--space-2) var(--space-1); font-size: var(--font-size-xs); font-weight: 600; color: var(--text-tertiary); }
</style>
