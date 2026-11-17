<script setup lang="ts">
// Demo login (plan 6, decision 10-2): seeded accounts, one per role, listed so a presenter can switch in one click.
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { get } from '@/api/client'
import type { User } from '@/api/types'
import { useSession } from '@/stores/session'
import { t } from '@/strings'

const session = useSession()
const router = useRouter()
const route = useRoute()
const qc = useQueryClient()
const users = ref<User[]>([])
const userId = ref('')
const password = ref('demo')
const error = ref('')
const busy = ref(false)

onMounted(async () => {
  try { users.value = await get<User[]>('/auth/users'); userId.value = users.value[0]?.id ?? '' }
  catch (e) { error.value = String((e as Error).message) }
})

async function signIn(id = userId.value) {
  busy.value = true; error.value = ''
  try {
    await session.login(id, password.value)
    qc.clear()
    router.replace(typeof route.query.next === 'string' ? route.query.next : '/')
  } catch (e) {
    error.value = (e as Error).message || t.login.failed
  } finally { busy.value = false }
}
</script>

<template>
  <div class="login">
    <div class="card panel">
      <div class="brand"><div class="logo" /><h1>{{ t.app }}</h1></div>
      <h2>{{ t.login.title }}</h2>
      <p class="muted">{{ t.login.subtitle }}</p>
      <div class="users">
        <button v-for="u in users" :key="u.id" class="user" :disabled="busy" :data-testid="`login-${u.id}`" @click="signIn(u.id)">
          <span class="label">{{ u.name }}</span>
          <span class="caption">{{ t.roles[u.role] }}</span>
        </button>
      </div>
      <hr class="divider">
      <form class="stack" @submit.prevent="signIn()">
        <label class="field"><span>{{ t.login.user }}</span>
          <select v-model="userId" class="select"><option v-for="u in users" :key="u.id" :value="u.id">{{ u.name }}</option></select>
        </label>
        <label class="field"><span>{{ t.login.password }}</span>
          <input v-model="password" class="input" type="password" autocomplete="current-password">
        </label>
        <div v-if="error" class="badge tone-error" role="alert">{{ error }}</div>
        <button class="btn primary" type="submit" :disabled="busy || !userId">{{ t.login.submit }}</button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.login { min-height: 100%; display: grid; place-items: center; padding: var(--space-6); }
.card { width: 440px; padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-2); }
.brand { display: flex; align-items: center; gap: var(--space-3); margin-bottom: var(--space-4); }
.logo { width: 28px; height: 28px; border-radius: var(--radius-sm); background: var(--action-primary); }
.users { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
.user {
  display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: var(--space-2) var(--space-3);
  font: inherit; color: var(--text-primary); text-align: left; background: var(--bg-surface);
  border: 1px solid var(--border-default); border-radius: var(--radius-sm); cursor: pointer;
}
.user:hover { background: var(--bg-selected); border-color: var(--action-primary); }
</style>
