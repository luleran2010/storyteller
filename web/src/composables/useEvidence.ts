import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

// The evidence panel (plan 4.1) is opened from any number, citation or badge. Its marker lives in the URL (?ev=) so
// links can be shared; the back-stack (headline -> input -> document) is kept in memory.
const stack = ref<{ marker: string; from: string | null }[]>([])
const origin = ref<string | null>(null)

export function useEvidence() {
  const route = useRoute()
  const router = useRouter()
  const marker = computed(() => (typeof route.query.ev === 'string' ? route.query.ev : null))

  function setMarker(m: string | null) {
    const query = { ...route.query }
    if (m) query.ev = m
    else delete query.ev
    router.replace({ query })
  }

  /** Open a marker; `from` names where it was opened ("chat answer"), shown above the panel title. */
  function open(m: string, from?: string) {
    if (marker.value && marker.value !== m) stack.value.push({ marker: marker.value, from: origin.value })
    else if (!marker.value) stack.value = []
    if (from !== undefined || !marker.value) origin.value = from ?? null
    setMarker(m)
  }

  function back() {
    const prev = stack.value.pop()
    if (prev) { origin.value = prev.from; setMarker(prev.marker) }
  }

  function close() { stack.value = []; origin.value = null; setMarker(null) }

  const canGoBack = computed(() => stack.value.length > 0)
  return { marker, open, back, close, canGoBack, origin }
}
