import { ref, watchEffect, type MaybeRefOrGetter, toValue } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

export interface Crumb { label: string; to?: RouteLocationRaw }
export const crumbs = ref<Crumb[]>([])

/** Set the top bar breadcrumb for the current screen. */
export function useCrumbs(items: MaybeRefOrGetter<Crumb[]>) {
  watchEffect(() => { crumbs.value = toValue(items) })
}
