<script setup lang="ts">
import { computed, ref, watch } from "vue"

const props = defineProps<{ value?: string | null; label: string; emptyText?: string }>()
const text = computed(() => props.value?.trim() || "")
const copying = ref(false)
const feedback = ref("")

watch(text, () => { feedback.value = "" })

function copyOnLocalHttp(value: string) {
  const focused = document.activeElement
  const field = document.createElement("textarea")
  field.value = value
  field.readOnly = true
  field.style.cssText = "position:fixed;top:0;left:-9999px"
  document.body.append(field)
  try {
    field.select()
    return document.execCommand("copy")
  } finally {
    field.remove()
    if (focused instanceof HTMLElement) focused.focus({ preventScroll: true })
  }
}

async function copy() {
  const value = text.value
  if (!value || copying.value) return
  copying.value = true
  feedback.value = ""
  let succeeded = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value)
      succeeded = true
    } else {
      succeeded = copyOnLocalHttp(value)
    }
  } catch {
    succeeded = false
  } finally {
    if (value === text.value) feedback.value = succeeded ? "已复制" : "复制失败"
    copying.value = false
  }
}
</script>

<template>
  <span class="copyable-value">
    <span>{{ text || emptyText || "—" }}</span>
    <button v-if="text" type="button" class="button secondary compact copy-button"
      :aria-label="'复制' + label" :disabled="copying" @click="copy">
      <span aria-live="polite">{{ feedback || "复制" }}</span>
    </button>
  </span>
</template>

<style scoped>
.copyable-value { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-1) var(--space-2); }
.copy-button { white-space: nowrap; }
@media (min-width: 801px) {
  .copy-button { min-height: 26px; padding: 2px var(--space-2); }
}
</style>
