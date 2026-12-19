<script setup lang="ts">
import { onMounted, reactive, ref } from "vue"
import { api } from "../api"
import { formatMoney } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"

interface RefundApplication {
  order_no: string
  order_type: string
  amount_cents: number
  status: string
  reason: string
  review_reason: string
  reviewed_by: string | null
  refund_no: string | null
  refund_status: string | null
  contact_phone: string | null
}

interface ReviewPage {
  items: RefundApplication[]
  total: number
  page: number
  page_size: number
}

const sections = [
  { key: "pending", title: "待审核", empty: "暂无待审核申请" },
  { key: "completed", title: "已完成", empty: "暂无已完成的审核记录" },
] as const
type ReviewSection = typeof sections[number]["key"]
function emptyList(): { data: ReviewPage; loading: boolean; error: string; request: number; requestedPage: number } {
  return { data: { items: [], total: 0, page: 1, page_size: 20 }, loading: true, error: "", request: 0, requestedPage: 1 }
}

const lists = reactive({ pending: emptyList(), completed: emptyList() })
const activeSection = ref<ReviewSection>("pending")
const search = ref("")
const appliedCode = ref("")
const reviewNotes = ref<Record<string, string>>({})
const reviewing = ref(false)
const reviewError = ref("")
const notice = ref("")
const statusLabels: Record<string, string> = { PENDING: "待审核", APPROVED: "已通过", REJECTED: "已拒绝" }
const refundLabels: Record<string, string> = {
  ACCEPTED: "退款处理中", PROCESSING: "退款处理中", SUCCESS: "已退款",
  FAILED: "退款失败", CLOSED: "退款已关闭", UNKNOWN: "退款结果待确认",
}

function lastPage(section: ReviewSection) {
  const { total, page_size } = lists[section].data
  return Math.max(1, Math.ceil(total / page_size))
}

async function loadSection(section: ReviewSection, page = 1) {
  const list = lists[section]
  const request = ++list.request
  list.loading = true
  list.error = ""
  list.requestedPage = page
  const query = new URLSearchParams({ page: String(page) })
  if (section === "completed" && appliedCode.value) query.set("code", appliedCode.value)
  try {
    const result = await api.get<ReviewPage>(`/operations/refund-applications/${section}?${query}`)
    if (request !== list.request) return
    list.data = result
    if (page > lastPage(section)) await loadSection(section, lastPage(section))
  } catch (cause) {
    if (request === list.request) list.error = cause instanceof Error ? cause.message : "退款申请读取失败"
  } finally {
    if (request === list.request) list.loading = false
  }
}

function load() {
  return Promise.all([loadSection("pending"), loadSection("completed")])
}

function searchCompleted() {
  if (lists.completed.loading || reviewing.value) return
  appliedCode.value = search.value.trim()
  void loadSection("completed")
}

function clearSearch() {
  search.value = ""
  searchCompleted()
}

async function reviewApplication(item: RefundApplication, approve: boolean) {
  if (reviewing.value || lists.pending.loading) return
  reviewing.value = true
  reviewError.value = ""
  notice.value = ""
  const reason = (reviewNotes.value[item.order_no] || "").trim()
  try {
    const result = await api.post<RefundApplication>(
      `/operations/refund-applications/${encodeURIComponent(item.order_no)}/review`,
      { approve, reason },
    )
    delete reviewNotes.value[item.order_no]
    if (!approve) notice.value = "申请已拒绝，未使用票券可继续核验"
    else if (result.refund_status === "SUCCESS") notice.value = "审核通过，票款已原路退回"
    else if (result.refund_status === "FAILED") notice.value = "审核通过，退款失败，请在异常看板查看"
    else notice.value = "审核通过，退款处理中"
    await load()
  } catch (cause) {
    reviewError.value = cause instanceof Error ? cause.message : "审核失败"
  } finally {
    reviewing.value = false
  }
}

onMounted(load)
</script>

<template>
  <PageHeader eyebrow="REFUND REVIEW" title="退款审核" description="审核会员退款申请，查看退款单和到账状态。">
    <div class="refund-sections" role="group" aria-label="退款审核板块">
      <button v-for="section in sections" :key="section.key" type="button" class="button compact"
        :class="activeSection === section.key ? 'primary' : 'secondary'"
        :aria-pressed="activeSection === section.key" @click="activeSection = section.key">{{ section.title }}</button>
    </div>
    <button type="button" class="button secondary" :disabled="lists.pending.loading || lists.completed.loading || reviewing" @click="load">刷新</button>
  </PageHeader>
  <p v-if="notice" class="success-note" role="status">{{ notice }}</p>
  <section v-for="section in sections" v-show="activeSection === section.key" :key="section.key" class="panel refund-review-panel" :aria-label="section.title">
    <div class="panel-head"><h2>{{ section.title }}</h2><span>共 {{ lists[section.key].data.total }} 笔</span></div>
    <form v-if="section.key === 'completed'" class="refund-search" @submit.prevent="searchCompleted">
      <input v-model="search" class="inline-input" aria-label="搜索已完成的退款审核" placeholder="输入完整手机号或订单号" maxlength="80" autocomplete="off" />
      <button type="submit" class="button secondary compact" :disabled="lists.completed.loading || reviewing">查询</button>
      <button v-if="appliedCode" type="button" class="button secondary compact" :disabled="lists.completed.loading || reviewing" @click="clearSearch">清除筛选</button>
    </form>
    <p v-if="section.key === 'pending' && reviewError" class="form-error" role="alert">{{ reviewError }}</p>
    <DataState :loading="lists[section.key].loading" :error="lists[section.key].error"
      :empty="!lists[section.key].data.items.length"
      :empty-text="section.key === 'completed' && appliedCode ? '未找到匹配的审核记录' : section.empty"
      @retry="loadSection(section.key, lists[section.key].requestedPage)">
      <article v-for="item in lists[section.key].data.items" :key="item.order_no" class="refund-application">
        <div class="refund-application-head">
          <strong class="mono">{{ item.order_no }}</strong>
          <span class="muted">{{ item.order_type === 'TICKET' ? '公共票' : '私汤' }}</span>
          <span>{{ item.reviewed_by === 'system' ? '自动受理' : statusLabels[item.status] || item.status }}</span>
          <span v-if="item.contact_phone" class="muted">联系电话 {{ item.contact_phone }}</span>
          <strong class="refund-amount">¥{{ formatMoney(item.amount_cents) }}</strong>
        </div>
        <p><strong>申请原因</strong> {{ item.reason }}</p>
        <p v-if="item.review_reason" class="hint">审核意见 {{ item.review_reason }}</p>
        <p v-if="item.refund_no" class="hint">退款单 {{ item.refund_no }} · {{ refundLabels[item.refund_status || ''] || item.refund_status || '退款结果待确认' }}</p>
        <template v-if="section.key === 'pending'">
          <label>审核意见（选填）
            <textarea v-model="reviewNotes[item.order_no]" rows="2" maxlength="500" :disabled="reviewing" placeholder="可填写通过或拒绝的原因" />
          </label>
          <div class="button-row">
            <button type="button" class="button secondary" :disabled="reviewing" @click="reviewApplication(item, false)">拒绝申请</button>
            <button type="button" class="button primary" :disabled="reviewing" @click="reviewApplication(item, true)">审核通过并退款</button>
          </div>
        </template>
      </article>
    </DataState>
    <div v-if="!lists[section.key].error && lastPage(section.key) > 1" class="refund-pagination">
      <span>第 {{ lists[section.key].data.page }} / {{ lastPage(section.key) }} 页</span>
      <button type="button" class="button secondary compact" :disabled="lists[section.key].loading || reviewing || lists[section.key].data.page <= 1"
        @click="loadSection(section.key, lists[section.key].data.page - 1)">上一页</button>
      <button type="button" class="button secondary compact" :disabled="lists[section.key].loading || reviewing || lists[section.key].data.page >= lastPage(section.key)"
        @click="loadSection(section.key, lists[section.key].data.page + 1)">下一页</button>
    </div>
  </section>
</template>

<style scoped>
.refund-review-panel { margin: 0 var(--space-9) var(--space-6); }
.refund-review-panel :deep(.data-state) { margin: 0; }
.refund-sections, .refund-search, .refund-pagination { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-3); }
.refund-search { margin-bottom: var(--space-4); }
.refund-search input { flex: 1 1 16rem; min-width: 0; max-width: 24rem; }
.refund-pagination { justify-content: flex-end; color: var(--muted); font-size: 13px; }
.refund-application { padding: var(--space-5) 0; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
.refund-application-head { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-3); }
.refund-application p { margin: var(--space-3) 0; }
.refund-amount { margin-inline-start: auto; }
.refund-application textarea { display: block; width: 100%; max-width: 42rem; margin-top: var(--space-2); }
@media (max-width: 760px) {
  .refund-review-panel { margin-inline: var(--space-5); }
}
</style>
