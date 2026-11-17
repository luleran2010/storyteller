<script setup lang="ts">
import { useCrumbs } from '@/composables/useCrumbs'

const props = defineProps<{ title: string; phase: string }>()
useCrumbs(() => [{ label: props.title }])
</script>

<template>
  <div class="page">
    <div class="page-header"><h1>{{ title }}</h1></div>
    <div class="panel empty">This screen is built in phase {{ phase }}.</div>
  </div>
</template>
