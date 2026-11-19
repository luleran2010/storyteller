<script setup lang="ts">
// Graph tab (plan 3.4): the trace explorer drawn by the app instead of embedding the backend's HTML page, so it
// uses the design tokens, follows the theme, works where frames are blocked, and its values open the evidence panel
// (rule 1). The dependency graph around a root step (Inputs / Effects, depth, All, Back) fills the width; the
// filterable step list and the selected step's details are drawers over the canvas (left and right), opened from the
// toolbar; a node click opens the details, Escape or the close button closes them. Layout ported from
// storyteller/tracecalc/graph_template.html: columns by longest path from the root, rows ordered by the mean
// position of their neighbours (a few sweeps), bezier edges.
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { Search, ArrowLeft, PanelLeft, PanelRight, X } from 'lucide-vue-next'
import type { Step } from './TraceTable.vue'
import ValueCell from './ValueCell.vue'
import QualifierList from './QualifierList.vue'
import EvidenceItem from './EvidenceItem.vue'
import { formatValue } from '@/lib/format'
import { useEvidence } from '@/composables/useEvidence'
import type { Evidence } from '@/api/types'

const props = defineProps<{
  traceId: string; steps: Record<string, Step>; headlineIds: string[]; frame: Record<string, string>; projectKeys?: Set<string>; stale?: boolean
  /** step to select on open (?step=, e.g. from the evidence panel's "Open graph") */
  focus?: string | null
}>()
const ev = useEvidence()

const list = computed(() => Object.values(props.steps))
const index = computed(() => new Map(list.value.map((s, i) => [s.id, i])))
const usedBy = computed(() => {
  const m = new Map<string, string[]>()
  for (const s of list.value) for (const d of s.depends_on ?? []) if (props.steps[d]) m.set(d, [...(m.get(d) ?? []), s.id])
  return m
})
const deps = (id: string) => (props.steps[id]?.depends_on ?? []).filter(d => props.steps[d])
const uses = (id: string) => usedBy.value.get(id) ?? []

const state = reactive({ root: '', sel: '', depth: 3 as number, dir: 'up' as 'up' | 'down', history: [] as { root: string; dir: 'up' | 'down' }[] })
watch(() => [props.traceId, props.headlineIds.join()], () => {
  const r = props.headlineIds.find(h => props.steps[h]) ?? list.value[list.value.length - 1]?.id ?? ''
  Object.assign(state, { root: r, sel: r, depth: 3, dir: 'up', history: [] })
}, { immediate: true })

// ---- layout (node 228 × 60, column gap 60, row gap 12, padding 20) ---------------------------------------------------
const W = 228, H = 60, CG = 60, RG = 12, PAD = 20
const fwd = (id: string) => (state.dir === 'up' ? deps(id) : uses(id))
const back = (id: string) => (state.dir === 'up' ? uses(id) : deps(id))
const layout = computed(() => {
  const root = state.root
  if (!props.steps[root]) return { nodes: [] as string[], xy: new Map<string, { x: number; y: number }>(), width: 0, height: 0, hidden: (_: string) => 0, edges: [] as { from: string; to: string; d: string }[] }
  const dist = new Map([[root, 0]])
  let frontier = [root]
  while (frontier.length) {
    const nxt: string[] = []
    for (const id of frontier) {
      const d = dist.get(id)!
      if (d >= state.depth) continue
      for (const n of fwd(id)) if (!dist.has(n)) { dist.set(n, d + 1); nxt.push(n) }
    }
    frontier = nxt
  }
  const up = state.dir === 'up'
  const nodes = [...dist.keys()].sort((a, b) => index.value.get(a)! - index.value.get(b)!)
  const col = new Map(nodes.map(id => [id, 0]))
  // longest path from the root; trace order is topological, so walk it from the root's side
  for (const id of up ? [...nodes].reverse() : nodes) for (const nb of fwd(id)) if (col.has(nb)) col.set(nb, Math.max(col.get(nb)!, col.get(id)! + 1))
  const maxCol = Math.max(...col.values())
  const cols: string[][] = Array.from({ length: maxCol + 1 }, () => [])
  nodes.forEach(id => cols[col.get(id)!].push(id))
  const pos = new Map<string, number>()
  const setPos = () => cols.forEach(c => c.forEach((id, i) => pos.set(id, (i + 0.5) / c.length)))
  setPos()
  const mean = (ids: string[]) => { const v = ids.filter(x => pos.has(x)).map(x => pos.get(x)!); return v.length ? v.reduce((a, b) => a + b) / v.length : null }
  for (let it = 0; it < 6; it++) {
    for (let c = 1; c <= maxCol; c++) {
      const key = (id: string) => mean(back(id).filter(x => col.has(x)))
      cols[c].sort((a, b) => (key(a) ?? pos.get(a)!) - (key(b) ?? pos.get(b)!)); setPos()
    }
    for (let c = maxCol - 1; c >= 0; c--) {
      const key = (id: string) => mean(fwd(id).filter(x => col.has(x)))
      cols[c].sort((a, b) => (key(a) ?? pos.get(a)!) - (key(b) ?? pos.get(b)!)); setPos()
    }
  }
  const rows = Math.max(...cols.map(c => c.length))
  const xy = new Map<string, { x: number; y: number }>()
  cols.forEach((c, ci) => {
    const off = (rows - c.length) * (H + RG) / 2
    const x = PAD + (up ? maxCol - ci : ci) * (W + CG)
    c.forEach((id, i) => xy.set(id, { x, y: PAD + off + i * (H + RG) }))
  })
  const inSet = new Set(nodes)
  const edges = nodes.flatMap(id => deps(id).filter(d => inSet.has(d)).map(dep => {
    const a = xy.get(dep)!, b = xy.get(id)!
    const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, mx = (x1 + x2) / 2
    return { from: dep, to: id, d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}` }
  }))
  return {
    nodes, xy, edges,
    width: PAD * 2 + (maxCol + 1) * W + maxCol * CG, height: PAD * 2 + rows * (H + RG) - RG,
    hidden: (id: string) => fwd(id).filter(d => !dist.has(d)).length,
  }
})

// ---- presentation ------------------------------------------------------------------------------------------------------
function isProject(s: Step) {
  const key = (s.notes ?? []).map(n => /^fact (.+)$/.exec(n)?.[1]).find(Boolean)
  return !!key && !!props.projectKeys?.has(key)
}
function basis(s: Step) { return s.qualifiers?.basis ?? props.frame.basis }
function status(s: Step): string | null {
  if (props.stale) return 'stale'
  if (isProject(s)) return 'project_assumption'
  const b = basis(s)
  if (b === 'what_if') return 'what_if'
  if (b === 'assumption' || b === 'estimated') return 'assumption'
  return null
}
const KINDS = ['input', 'factor', 'constant', 'calculated'] as const
const kindClass = (k: string) => `k-${(KINDS as readonly string[]).includes(k) ? k : 'constant'}`
const unitOf = (u: string) => (u === '-' ? '' : u)
const trunc = (t: string, n: number) => (t.length > n ? `${t.slice(0, n - 1)}…` : t)
const near = computed(() => new Set([state.sel, ...deps(state.sel), ...uses(state.sel)]))
const marker = (id: string) => `{{${props.traceId}::${id}}}`

// ---- steps list --------------------------------------------------------------------------------------------------------
const filter = ref('')
const groups = computed(() => {
  const q = filter.value.trim().toLowerCase()
  const out: { group: string; items: Step[] }[] = []
  for (const s of list.value) {
    const hay = [s.id, s.label, s.legal_ref, s.unit, ...(s.evidence ?? []).map(e => e.source), ...Object.values(s.qualifiers ?? {})].join(' ').toLowerCase()
    if (q && !hay.includes(q)) continue
    const g = s.id.split(/[.[]/)[0]
    if (out[out.length - 1]?.group !== g) out.push({ group: g, items: [] })
    out[out.length - 1].items.push(s)
  }
  return out
})

// ---- drawers -----------------------------------------------------------------------------------------------------------
// while a drawer is open the canvas gets that much extra room on its side, so every node can be scrolled clear of it
const STEPS_W = 260, DETAILS_W = 340
const stepsOpen = ref(false)
const detailsOpen = ref(false)
const padL = computed(() => (stepsOpen.value ? STEPS_W : 0))
const padR = computed(() => (detailsOpen.value && props.steps[state.sel] ? DETAILS_W : 0))

// ---- actions -----------------------------------------------------------------------------------------------------------
const scroller = ref<HTMLElement>()
const listBox = ref<HTMLElement>()
function select(id: string) { state.sel = id; detailsOpen.value = true }
async function setRoot(id: string, dir?: 'up' | 'down', fromHistory = false) {
  if (!fromHistory && (id !== state.root || (dir && dir !== state.dir))) state.history.push({ root: state.root, dir: state.dir })
  const hasIn = deps(id).length, hasOut = uses(id).length
  state.dir = dir ?? (!hasIn ? 'down' : !hasOut ? 'up' : state.dir)
  state.root = id
  state.sel = id
  await nextTick()
  const sc = scroller.value, r = layout.value.xy.get(id)
  if (sc && r) { sc.scrollLeft = state.dir === 'up' ? sc.scrollWidth : 0; sc.scrollTop = Math.max(0, r.y - sc.clientHeight / 2 + H / 2) }
  listBox.value?.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'nearest' })
}
function goBack() { const h = state.history.pop(); if (h) void setRoot(h.root, h.dir, true) }
function less() { state.depth = state.depth === Infinity ? 4 : Math.max(1, state.depth - 1) }
function more() { if (state.depth !== Infinity) state.depth += 1 }
function toggleAll() { state.depth = state.depth === Infinity ? 3 : Infinity }
function onNodeKey(e: KeyboardEvent, id: string) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (e.shiftKey) void setRoot(id); else select(id) }
}
watch(() => state.root, () => nextTick(() => { const sc = scroller.value; if (sc) sc.scrollLeft = state.dir === 'up' ? sc.scrollWidth : 0 }), { immediate: true })

// focus: select the step's node; if the headline's graph does not reach it, make the step the root. Then scroll the
// node and its list entry into view.
async function focusStep(id: string | null | undefined) {
  if (!id || !props.steps[id]) return
  if (layout.value.xy.has(id)) state.sel = id
  else await setRoot(id, undefined, true)
  detailsOpen.value = true
  await nextTick()
  const sc = scroller.value, p = layout.value.xy.get(id)
  if (sc && p) {
    // centre it in the part of the canvas no drawer covers
    sc.scrollLeft = Math.max(0, p.x + W / 2 - (sc.clientWidth - padL.value - padR.value) / 2)
    sc.scrollTop = Math.max(0, p.y - sc.clientHeight / 2 + H / 2)
  }
  listBox.value?.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'nearest' })
}
watch(() => [props.focus, props.traceId], () => { void focusStep(props.focus) }, { immediate: true, flush: 'post' })

const sel = computed(() => props.steps[state.sel])
const quals = computed(() => ({ ...props.frame, ...(sel.value?.qualifiers ?? {}) }))
const alternatives = computed(() => (sel.value?.alternatives ?? []) as { value: string; unit: string; reason: string; evidence: Evidence }[])
</script>

<template>
  <div class="tg" data-testid="trace-graph">
    <!-- graph -->
    <section class="col graph" aria-label="Dependency graph">
      <div class="toolbar">
        <button type="button" class="btn" :class="{ on: stepsOpen }" :aria-pressed="stepsOpen" aria-controls="tg-steps"
          data-testid="toggle-steps" @click="stepsOpen = !stepsOpen"><PanelLeft aria-hidden="true" />Steps</button>
        <button type="button" class="btn" :disabled="!state.history.length" @click="goBack"><ArrowLeft aria-hidden="true" />Back</button>
        <div class="root-name"><span class="dir-word">{{ state.dir === 'up' ? 'Inputs to' : 'Effects of' }}</span>
          <span class="label">{{ steps[state.root]?.label }}</span></div>
        <div class="segmented" role="group" aria-label="Direction">
          <button type="button" :aria-pressed="state.dir === 'up'" :disabled="!deps(state.root).length" @click="setRoot(state.root, 'up')">Inputs</button>
          <button type="button" :aria-pressed="state.dir === 'down'" :disabled="!uses(state.root).length" @click="setRoot(state.root, 'down')">Effects</button>
        </div>
        <div class="depth" role="group" aria-label="Depth">
          <button type="button" class="icon-btn sm" aria-label="Fewer levels" :disabled="state.depth !== Infinity && state.depth <= 1" @click="less">−</button>
          <span class="mono">{{ state.depth === Infinity ? 'all' : `${state.depth} lvl` }}</span>
          <button type="button" class="icon-btn sm" aria-label="More levels" :disabled="state.depth === Infinity" @click="more">+</button>
        </div>
        <button type="button" class="btn" :aria-pressed="state.depth === Infinity" :class="{ on: state.depth === Infinity }" @click="toggleAll">All</button>
        <button type="button" class="btn" :class="{ on: detailsOpen && sel }" :aria-pressed="detailsOpen && !!sel" aria-controls="tg-details"
          :disabled="!sel" data-testid="toggle-details" @click="detailsOpen = !detailsOpen"><PanelRight aria-hidden="true" />Details</button>
      </div>
      <div class="legend" aria-label="Legend">
        <span v-for="k in KINDS" :key="k"><i :class="kindClass(k)" />{{ k }}</span>
        <span><i class="proj-swatch" />project assumption</span>
        <span><i class="whatif-swatch" />what-if</span>
      </div>
      <div class="stage">
        <div ref="scroller" class="canvas">
          <div class="canvas-inner" :style="{ paddingLeft: `${padL}px`, paddingRight: `${padR}px` }">
          <svg :width="layout.width" :height="layout.height" :viewBox="`0 0 ${layout.width} ${layout.height}`" role="group" :aria-label="`${state.dir === 'up' ? 'Inputs to' : 'Effects of'} ${steps[state.root]?.label}`">
            <path v-for="e in layout.edges" :key="`${e.from}>${e.to}`" class="edge" :class="{ hot: e.from === state.sel || e.to === state.sel }" :d="e.d" />
            <g v-for="id in layout.nodes" :key="id" class="node" tabindex="0" role="button"
              :class="{ root: id === state.root, sel: id === state.sel, dim: state.sel !== state.root && !near.has(id), proj: isProject(steps[id]), whatif: basis(steps[id]) === 'what_if', stale }"
              :transform="`translate(${layout.xy.get(id)!.x},${layout.xy.get(id)!.y})`"
              :aria-label="`${steps[id].label}: ${formatValue(steps[id].value, unitOf(steps[id].unit))}`" :data-id="id"
              @click="select(id)" @dblclick="setRoot(id)" @keydown="onNodeKey($event, id)">
              <title>{{ steps[id].label }}&#10;{{ id }}{{ steps[id].legal_ref ? `\n${steps[id].legal_ref}` : '' }}&#10;Double-click or Shift+Enter: make it the root</title>
              <rect class="box" :width="W" :height="H" rx="4" />
              <rect :class="kindClass(steps[id].kind)" x="10" y="9" width="7" height="7" rx="1.5" />
              <text class="kind" :class="kindClass(steps[id].kind)" x="22" y="16">{{ steps[id].kind }}</text>
              <text v-if="layout.hidden(id)" class="more" :x="W - 10" y="16" text-anchor="end">+{{ layout.hidden(id) }} {{ state.dir === 'up' ? (layout.hidden(id) > 1 ? 'inputs' : 'input') : (layout.hidden(id) > 1 ? 'uses' : 'use') }}</text>
              <text v-else-if="isProject(steps[id]) || basis(steps[id]) === 'what_if'" class="tag" :x="W - 10" y="16" text-anchor="end">{{ isProject(steps[id]) ? 'project assumption' : 'what-if' }}</text>
              <text class="lab" x="10" y="34">{{ trunc(steps[id].label, 33) }}</text>
              <text class="num" x="10" y="51">{{ formatValue(steps[id].value, null) }}<tspan class="unit" dx="5">{{ unitOf(steps[id].unit) }}</tspan></text>
            </g>
          </svg>
          </div>
        </div>
        <!-- steps drawer -->
        <Transition name="tg-left">
          <section v-show="stepsOpen" id="tg-steps" class="drawer left steps" aria-label="Steps" @keydown.esc.stop="stepsOpen = false">
            <div class="col-head">Steps
              <button type="button" class="icon-btn close" aria-label="Close steps" @click="stepsOpen = false"><X aria-hidden="true" /></button></div>
            <label class="fb-search filter"><Search aria-hidden="true" />
              <input v-model="filter" type="search" placeholder="Filter by name, id, reference or source" aria-label="Filter steps"></label>
            <div ref="listBox" class="list">
              <template v-for="g in groups" :key="g.group">
                <div class="group mono">{{ g.group }}</div>
                <button v-for="s in g.items" :key="s.id" type="button" class="item" :class="{ on: s.id === state.sel }" :data-id="s.id" @click="setRoot(s.id)">
                  <span class="item-label">{{ s.label }}</span>
                  <span class="item-val">{{ formatValue(s.value, unitOf(s.unit)) }}</span>
                </button>
              </template>
              <p v-if="!groups.length" class="muted pad">No step matches this filter. Clear it to see all steps.</p>
            </div>
          </section>
        </Transition>
        <!-- step details drawer -->
        <Transition name="tg-right">
          <section v-if="sel && detailsOpen" id="tg-details" class="drawer right details" aria-label="Step details" @keydown.esc.stop="detailsOpen = false">
            <div class="col-head">Step details
              <button type="button" class="icon-btn close" aria-label="Close step details" @click="detailsOpen = false"><X aria-hidden="true" /></button></div>
            <div class="d-body">
              <span class="kind-tag" :class="`c-${kindClass(sel.kind)}`">{{ sel.kind }}</span>
              <h2 class="d-title">{{ sel.label }}</h2>
              <ValueCell :value="sel.value" :unit="unitOf(sel.unit)" :marker="marker(sel.id)" size="lg" from="trace graph" :status="status(sel)" />
              <dl class="kv">
                <template v-if="sel.legal_ref"><dt>Reference</dt><dd>{{ sel.legal_ref }}</dd></template>
                <dt>Step id</dt><dd class="mono">{{ sel.id }}</dd>
              </dl>
              <div class="sub">Frame</div>
              <QualifierList :qualifiers="quals" />
              <template v-if="sel.formula"><div class="sub">Formula</div><div class="formula mono">{{ sel.formula }}</div></template>
              <template v-if="(sel.evidence ?? []).length || alternatives.length">
                <div class="sub">Evidence ({{ (sel.evidence ?? []).length }})</div>
                <EvidenceItem v-for="(e, i) in sel.evidence ?? []" :key="'e' + i" :evidence="{ ...e, status: (e.status ?? 'unknown') } as Evidence" @open="m => ev.open(m, 'trace graph')" />
                <EvidenceItem v-for="(a, i) in alternatives" :key="'a' + i" :evidence="a.evidence" :value="a.value" :unit="a.unit" :rejection="a.reason" @open="m => ev.open(m, 'trace graph')" />
              </template>
              <template v-if="(sel.notes ?? []).filter(n => !n.startsWith('fact ')).length">
                <div class="sub">Notes</div>
                <ul class="notes"><li v-for="n in (sel.notes ?? []).filter(n => !n.startsWith('fact '))" :key="n">{{ n }}</li></ul>
              </template>
              <div class="sub">Inputs ({{ deps(sel.id).length }})</div>
              <div v-if="deps(sel.id).length" class="links">
                <div v-for="d in deps(sel.id)" :key="d" class="link">
                  <button type="button" class="link-name" @click="layout.xy.has(d) ? select(d) : setRoot(d)">{{ steps[d].label }}</button>
                  <ValueCell :value="steps[d].value" :unit="unitOf(steps[d].unit)" :marker="marker(d)" from="trace graph" :status="status(steps[d])" />
                </div>
              </div>
              <p v-else class="muted">None. This value enters the calculation here.</p>
              <div class="sub">Used by ({{ uses(sel.id).length }})</div>
              <div v-if="uses(sel.id).length" class="links">
                <div v-for="u in uses(sel.id)" :key="u" class="link">
                  <button type="button" class="link-name" @click="layout.xy.has(u) ? select(u) : setRoot(u)">{{ steps[u].label }}</button>
                  <ValueCell :value="steps[u].value" :unit="unitOf(steps[u].unit)" :marker="marker(u)" from="trace graph" :status="status(steps[u])" />
                </div>
              </div>
              <p v-else class="muted">Nothing. This is a final result.</p>
              <div class="d-actions">
                <button v-if="deps(sel.id).length && !(sel.id === state.root && state.dir === 'up')" type="button" class="btn" @click="setRoot(sel.id, 'up')">Show its inputs</button>
                <button v-if="uses(sel.id).length && !(sel.id === state.root && state.dir === 'down')" type="button" class="btn" @click="setRoot(sel.id, 'down')">Show what it affects</button>
              </div>
            </div>
          </section>
        </Transition>
      </div>
    </section>
  </div>
</template>

<style scoped>
.tg { display: flex; height: 640px; }
.graph { flex: 1; min-width: 0; }
.col { display: flex; flex-direction: column; min-height: 0; background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); overflow: hidden; }
.col-head { padding: var(--space-3) var(--space-4) var(--space-2); font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); letter-spacing: 0.04em; text-transform: uppercase; color: var(--text-tertiary); }
/* steps */
.filter { width: auto; margin: 0 var(--space-3) var(--space-2); }
.list { flex: 1; overflow-y: auto; border-top: 1px solid var(--border-subtle); padding-bottom: var(--space-2); }
.group { padding: var(--space-2) var(--space-3) 2px; font-size: var(--font-size-xs); color: var(--text-tertiary); }
.item { display: flex; flex-direction: column; width: 100%; padding: 6px var(--space-3); text-align: left; font: inherit; color: var(--text-primary); background: none; border: 0; border-left: 3px solid transparent; cursor: pointer; }
.item:hover { background: var(--bg-muted); }
.item.on { background: var(--bg-selected); border-left-color: var(--action-primary); }
.item-label { line-height: 1.3; }
.item-val { font-size: var(--font-size-xs); color: var(--text-secondary); font-variant-numeric: tabular-nums; }
.pad { padding: 0 var(--space-3); }
/* graph toolbar and legend */
.toolbar { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--space-3); flex-wrap: wrap; border-bottom: 1px solid var(--border-subtle); }
.root-name { flex: 1; min-width: 160px; display: flex; flex-direction: column; line-height: 1.25; }
.dir-word { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.root-name .label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.segmented { display: inline-flex; border: 1px solid var(--border-default); border-radius: var(--radius-sm); overflow: hidden; }
.segmented button { font: inherit; height: 30px; padding: 0 var(--space-3); background: var(--bg-surface); color: var(--text-primary); border: 0; border-right: 1px solid var(--border-default); cursor: pointer; }
.segmented button:last-child { border-right: 0; }
.segmented button[aria-pressed='true'] { background: var(--action-primary); color: var(--text-on-action); font-weight: var(--font-weight-semibold); }
.segmented button:disabled { color: var(--text-disabled); cursor: default; }
.depth { display: inline-flex; align-items: center; gap: 2px; font-size: var(--font-size-xs); }
.icon-btn.sm { width: 26px; height: 26px; border: 1px solid var(--border-default); font-size: var(--font-size-md); }
.btn.on { background: var(--bg-selected); border-color: var(--action-primary); color: var(--text-link); }
.legend { display: flex; flex-wrap: wrap; gap: 4px var(--space-3); padding: 6px var(--space-3); font-size: var(--font-size-xs); color: var(--text-secondary); }
.legend span { display: inline-flex; align-items: center; gap: 5px; }
.legend i { width: 9px; height: 9px; border-radius: 2px; display: inline-block; }
.legend i.k-input { background: var(--status-info-fg); } .legend i.k-factor { background: var(--status-warning-fg); }
.legend i.k-constant { background: var(--status-neutral-fg); } .legend i.k-calculated { background: var(--status-success-fg); }
.proj-swatch { border: 1.5px dashed var(--status-info-fg); }
.whatif-swatch { border: 1.5px dotted var(--status-purple-fg); }
/* the canvas and the drawers over it */
.stage { position: relative; flex: 1; min-height: 0; display: flex; overflow: hidden; }
.canvas-inner { width: max-content; min-width: 100%; transition: padding 0.18s ease-out; }
.drawer {
  position: absolute; top: 0; bottom: 0; z-index: 2; display: flex; flex-direction: column; min-height: 0;
  background: var(--bg-surface); border: 0 solid var(--border-subtle);
}
.drawer.left { left: 0; width: min(260px, 85%); border-right-width: 1px; box-shadow: 8px 0 24px rgb(0 0 0 / 0.16); }
.drawer.right { right: 0; width: min(340px, 90%); border-left-width: 1px; box-shadow: -8px 0 24px rgb(0 0 0 / 0.16); }
.drawer .col-head { display: flex; align-items: center; justify-content: space-between; }
.close { width: 26px; height: 26px; margin: -4px -6px -4px 0; }
.tg-left-enter-active, .tg-left-leave-active, .tg-right-enter-active, .tg-right-leave-active { transition: transform 0.18s ease-out; }
.tg-left-enter-from, .tg-left-leave-to { transform: translateX(-100%); }
.tg-right-enter-from, .tg-right-leave-to { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) {
  .canvas-inner, .tg-left-enter-active, .tg-left-leave-active, .tg-right-enter-active, .tg-right-leave-active { transition: none; }
}
.canvas { flex: 1; overflow: auto; background-color: var(--bg-surface); background-image: radial-gradient(var(--border-subtle) 1px, transparent 1px); background-size: 16px 16px; }
/* svg: nodes and edges from the tokens */
svg { display: block; }
.edge { fill: none; stroke: var(--border-strong); stroke-width: 1.4; }
.edge.hot { stroke: var(--action-primary); stroke-width: 2; }
.node { cursor: pointer; outline: none; }
.node .box { fill: var(--bg-surface); stroke: var(--border-default); stroke-width: 1; }
.node:hover .box { stroke: var(--border-strong); }
.node.root .box { fill: var(--bg-selected); stroke: var(--action-primary); stroke-width: 1.5; }
.node.sel .box { stroke: var(--action-primary); stroke-width: 2; }
.node:focus-visible .box { stroke: var(--focus-ring); stroke-width: 2.5; }
.node.dim { opacity: 0.4; }
.node.proj .box { stroke: var(--status-info-fg); stroke-dasharray: 5 3; stroke-width: 1.4; }
.node.whatif .box { stroke: var(--status-purple-fg); stroke-dasharray: 2 3; }
rect.k-input, text.k-input { fill: var(--status-info-fg); }
rect.k-factor, text.k-factor { fill: var(--status-warning-fg); }
rect.k-constant, text.k-constant { fill: var(--status-neutral-fg); }
rect.k-calculated, text.k-calculated { fill: var(--status-success-fg); }
.kind { font-size: 10px; font-weight: var(--font-weight-semibold); text-transform: uppercase; letter-spacing: 0.04em; }
.more, .tag { font-size: 10px; fill: var(--text-tertiary); }
.tag { fill: var(--status-info-fg); }
.lab { font-size: 13px; fill: var(--text-primary); }
.num { font-size: 13px; font-weight: var(--font-weight-semibold); fill: var(--text-primary); font-variant-numeric: tabular-nums; }
.node.stale .num { fill: var(--status-warning-fg); }
.unit { font-weight: var(--font-weight-regular); fill: var(--text-tertiary); font-size: 11px; }
/* details */
.d-body { flex: 1; overflow-y: auto; padding: 0 var(--space-4) var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); align-items: flex-start; }
.d-body > * { max-width: 100%; }
.d-title { font-size: var(--font-size-lg); line-height: 1.33; }
.kind-tag.c-k-input { color: var(--status-info-fg); } .kind-tag.c-k-factor { color: var(--status-warning-fg); }
.kind-tag.c-k-calculated { color: var(--status-success-fg); }
.sub { margin-top: var(--space-2); font-size: var(--font-size-xs); font-weight: var(--font-weight-semibold); letter-spacing: 0.04em; text-transform: uppercase; color: var(--text-tertiary); }
.details .kv, .details :deep(.quals) { width: 100%; }
.formula { width: 100%; background: var(--bg-muted); padding: var(--space-2) 10px; border-radius: var(--radius-sm); font-size: var(--font-size-xs); word-break: break-word; }
.notes { margin: 0; padding-left: var(--space-4); }
.links { display: flex; flex-direction: column; gap: 6px; width: 100%; }
.link { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.link-name { font: inherit; text-align: left; color: var(--text-primary); background: none; border: 0; padding: 0; cursor: pointer; min-width: 0; }
.link-name:hover { color: var(--text-link); text-decoration: underline; }
.d-actions { display: flex; gap: var(--space-2); flex-wrap: wrap; margin-top: var(--space-2); }
</style>
