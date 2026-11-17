import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import App from './App.vue'
import { router } from './router'
import { setUnauthorizedHandler } from './api/client'
import { useSession } from './stores/session'
import './theme/tokens.css'
import './theme/base.css'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(router)
export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 15_000, retry: (n, e) => n < 1 && (e as { status?: number }).status !== 401 } },
})
app.use(VueQueryPlugin, { queryClient })

setUnauthorizedHandler(() => {
  const session = useSession()
  if (session.user) {
    session.user = null
    router.push({ name: 'login', query: { next: router.currentRoute.value.fullPath } })
  }
})

app.mount('#app')
