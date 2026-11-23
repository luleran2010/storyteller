<script setup lang="ts">
// Help icon button at the right end of the top bar (ST / TopBar, IconButton with question-line). It opens the help
// drawer (HelpDrawer) on "This page"; the ? key does the same (AppShell).
import { CircleHelp } from 'lucide-vue-next'
import { useUi } from '@/stores/ui'

const ui = useUi()
function toggle() { if (ui.helpOpen) ui.helpOpen = false; else ui.openHelp('page') }
</script>

<template>
  <button type="button" class="icon-btn help-btn" :class="{ on: ui.helpOpen }" aria-label="Help" title="Help (?)" :aria-expanded="ui.helpOpen"
    aria-keyshortcuts="?" data-testid="help" @click="toggle"><CircleHelp aria-hidden="true" /></button>
</template>
