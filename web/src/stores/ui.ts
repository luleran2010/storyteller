import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { safeStorage } from '@/lib/storage'

export type HelpTab = 'page' | 'workflow' | 'reading' | 'glossary'
export interface Toast { id: number; kind: 'error' | 'info' | 'success'; title: string; detail?: string }

export const useUi = defineStore('ui', () => {
  const stored = safeStorage.get('st:theme')
  const theme = ref<'light' | 'dark'>(stored === 'dark' || stored === 'light' ? stored
    : window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
  watch(theme, v => { document.documentElement.dataset.theme = v; safeStorage.set('st:theme', v) }, { immediate: true })

  const toasts = ref<Toast[]>([])
  let next = 1
  function toast(kind: Toast['kind'], title: string, detail?: string) {
    const id = next++
    toasts.value.push({ id, kind, title, detail })
    setTimeout(() => dismiss(id), kind === 'error' ? 9000 : 4000)
  }
  function dismiss(id: number) { toasts.value = toasts.value.filter(t => t.id !== id) }

  /** Show a request failure (problem JSON) as a toast; never swallow errors silently (plan 5). */
  function fail(e: unknown, title = 'Request failed') {
    const err = e as { title?: string; message?: string; detail?: unknown }
    const detail = typeof err.detail === 'string' ? err.detail : err.message ?? JSON.stringify(err.detail ?? e)
    toast('error', err.title && err.title !== 'Error' ? err.title : title, detail)
  }

  // help drawer (top bar "?", or the ? key) and the collapsed sidebar (remembered per browser)
  const helpOpen = ref(false)
  const helpTab = ref<HelpTab>('page')
  function openHelp(tab: HelpTab = 'page') { helpTab.value = tab; helpOpen.value = true }
  const sidebarCollapsed = ref(safeStorage.get('st:sidebar') === 'collapsed')
  watch(sidebarCollapsed, v => safeStorage.set('st:sidebar', v ? 'collapsed' : null))

  return { theme, toasts, toast, dismiss, fail, helpOpen, helpTab, openHelp, sidebarCollapsed }
})
