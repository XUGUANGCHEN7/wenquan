<script setup lang="ts" generic="T">
import { computed, onMounted, ref, shallowRef } from "vue"
import { api } from "../api"
import DataState from "./DataState.vue"

interface HistoryPage<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

const props = defineProps<{ title: string; endpoint: string }>()
const search = ref("")
const appliedCode = ref("")
const result = shallowRef<HistoryPage<T> | null>(null)
const loading = ref(true)
const error = ref("")
let generation = 0
let requestedPage = 1
const page = computed(() => result.value?.page ?? 1)
const lastPage = computed(() => result.value
  ? Math.max(1, Math.ceil(result.value.total / result.value.page_size))
  : 1)

async function load(target = page.value) {
  const request = ++generation
  requestedPage = target
  loading.value = true
  error.value = ""
  const params = new URLSearchParams({ code: appliedCode.value, page: String(target) })
  try {
    const response = await api.get<HistoryPage<T>>(`${props.endpoint}?${params}`)
    if (request === generation) result.value = response
  } catch (cause) {
    if (request === generation) error.value = cause instanceof Error ? cause.message : "历史核验记录读取失败"
  } finally {
    if (request === generation) loading.value = false
  }
}

function refresh() {
  return load(1)
}

function applySearch() {
  if (loading.value) return
  appliedCode.value = search.value.trim()
  void refresh()
}

function clearSearch() {
  search.value = ""
  applySearch()
}

onMounted(refresh)
defineExpose({ refresh })
</script>

<template>
  <section class="panel verification-history" :aria-label="title">
    <div class="panel-head">
      <h2>{{ title }}</h2>
      <button type="button" class="button secondary compact" :disabled="loading" @click="load()">刷新记录</button>
    </div>
    <form class="history-search" @submit.prevent="applySearch">
      <input v-model="search" class="inline-input" autocomplete="off" aria-label="按订单号或预留手机号查询历史核验记录" placeholder="输入订单号或预留手机号" maxlength="80" />
      <button type="submit" class="button secondary compact" :disabled="loading">查询</button>
      <button v-if="appliedCode" type="button" class="button secondary compact" :disabled="loading" @click="clearSearch">清除筛选</button>
    </form>
    <DataState :loading="loading" :error="error" :empty="!result?.items.length"
      :empty-text="appliedCode ? '未找到对应的核验记录' : '暂无历史核验记录'" @retry="load(requestedPage)">
      <div v-if="result" class="table-wrap">
        <slot :items="result.items" />
      </div>
    </DataState>
    <div v-if="!error && result && result.total > 0" class="history-pagination">
      <span>共 {{ result.total }} 条 · 第 {{ page }} / {{ lastPage }} 页</span>
      <button type="button" class="button secondary compact" :disabled="loading || page <= 1" @click="load(page - 1)">上一页</button>
      <button type="button" class="button secondary compact" :disabled="loading || page >= lastPage" @click="load(page + 1)">下一页</button>
    </div>
  </section>
</template>

<style scoped>
.verification-history { min-width: 0; }
.panel-head, .history-search, .history-pagination { flex-wrap: wrap; gap: var(--space-3); }
.history-search, .history-pagination { display: flex; align-items: center; }
.history-search { margin-bottom: var(--space-4); }
.history-search input { flex: 1 1 16rem; max-width: 24rem; min-width: 0; }
.history-pagination { justify-content: flex-end; margin-top: var(--space-4); color: var(--muted); font-size: 13px; }
</style>
