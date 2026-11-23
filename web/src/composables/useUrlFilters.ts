// List filters kept in the URL (router.replace, no history entry): a filtered list can be shared or bookmarked, and
// coming back from a detail page (breadcrumb, sidebar or Back) returns to the same filters (router.ts list memory).
// A value equal to its default is left out of the URL; an invalid value falls back to the default.
import { ref, shallowReactive, watch, type Ref } from 'vue'
import { useRoute, useRouter, type LocationQuery } from 'vue-router'

export function useUrlFilters() {
  const route = useRoute()
  const router = useRouter()
  const owner = route.name
  // reactive, so the watch below also tracks the fields added after it is set up
  const fields = shallowReactive<{ key: string; ref: Ref<string> | Ref<boolean>; def: string | boolean }[]>([])

  function text<T extends string = string>(key: string, def = '' as T, allowed?: readonly T[]): Ref<T> {
    const v = route.query[key]
    const init = typeof v === 'string' && (!allowed || allowed.includes(v as T)) ? (v as T) : def
    const r = ref(init) as Ref<T>
    fields.push({ key, ref: r, def })
    return r
  }
  function flag(key: string, def = false): Ref<boolean> {
    const v = route.query[key]
    const r = ref(v === undefined ? def : v === '1')
    fields.push({ key, ref: r, def })
    return r
  }

  watch(() => fields.map(f => f.ref.value), () => {
    if (route.name !== owner) return           // leaving the page: never write into the next page's URL
    const query: LocationQuery = { ...route.query }
    for (const f of fields) {
      const v = f.ref.value
      if (v === f.def) delete query[f.key]
      else query[f.key] = typeof v === 'boolean' ? (v ? '1' : '0') : v
    }
    if (JSON.stringify(query) !== JSON.stringify(route.query)) router.replace({ query })
  })

  return { text, flag }
}

/** Run `fn` once if the URL carries `?key=1` (a deep link such as "Run calculation" from search), then drop the key. */
export function useUrlAction(key: string, fn: () => void) {
  const route = useRoute()
  const router = useRouter()
  watch(() => route.query[key], v => {
    if (v !== '1') return
    fn()
    const query = { ...route.query }
    delete query[key]
    router.replace({ query })
  }, { immediate: true })
}
