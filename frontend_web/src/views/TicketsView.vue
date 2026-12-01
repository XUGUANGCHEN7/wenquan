<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import type { AccessOverview } from "../api/types"
import { api } from "../api"
import { useAuthStore } from "../stores/auth"
import { formatDateTime, formatMoney } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import StatusBadge from "../components/StatusBadge.vue"
import { createTicketVerification, type BatchResult, type TicketOrderLookup } from "./ticketVerification"

const lockers = ref<AccessOverview["lockers"]>([])
const lockerError = ref("")
const lockerLoading = ref(false)
const lockerStatusLabel = (status: string) => ({ FREE: "空闲", IN_USE: "使用中", BOUND: "使用中", DISABLED: "停用", RESERVED: "已预占" } as Record<string, string>)[status] || status
const lockerGroups = computed(() => [
  { zone: "MALE", label: "男柜区" }, { zone: "FEMALE", label: "女柜区" },
].map(group => {
  const zoneLockers = lockers.value.filter(locker => locker.zone === group.zone)
    .sort((left, right) => left.number.localeCompare(right.number, undefined, { numeric: true }))
  return { ...group, lockers: zoneLockers, freeCount: zoneLockers.filter(locker => locker.status === "FREE").length,
    inUseCount: zoneLockers.filter(locker => ["IN_USE", "BOUND", "RESERVED"].includes(locker.status)).length }
}))
async function loadLockers() {
  lockerLoading.value = true
  try { lockers.value = (await api.get<AccessOverview>("/operations/access/overview")).lockers; lockerError.value = "" }
  catch { lockers.value = []; lockerError.value = "柜位读取失败，请点击刷新空闲柜位重试" }
  finally { lockerLoading.value = false }
}
onMounted(loadLockers)
interface VerificationRecord { admission_id: string; ticket_no: string; order_no: string; category: string; price_cents: number; operator: string; admitted_at: string; locker: { number: string; zone: string } | null }
interface VerificationRecords { report_date: string; ticket_verifications: number; records: VerificationRecord[] }
const todayLocal = () => { const now = new Date(); return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}` }
const historyDate = ref(todayLocal()), historyLoading = ref(false), historyError = ref("")
const historyRecords = ref<VerificationRecord[]>([]), historyTotal = ref(0)
async function loadHistory() {
  historyLoading.value = true; historyError.value = ""
  try {
    const result = await api.get<VerificationRecords>(`/operations/verification-records?report_date=${encodeURIComponent(historyDate.value)}`)
    historyRecords.value = result.records; historyTotal.value = result.ticket_verifications
  } catch (cause) {
    historyRecords.value = []; historyTotal.value = 0
    historyError.value = cause instanceof Error ? cause.message : "读取核验记录失败"
  } finally { historyLoading.value = false }
}
const categoryLabel = (category: string) => category === "ADULT" ? "成人票" : category === "CHILD" ? "儿童票" : category
const operatorLabel = (operator: string) => ({ frontdesk: "前台", admin: "管理员", finance: "财务" } as Record<string, string>)[operator] || operator
onMounted(loadHistory)
const auth = useAuthStore()
const model = createTicketVerification({
  lookup: async code => {
    const [order] = await Promise.all([api.get<TicketOrderLookup>(`/operations/orders/${encodeURIComponent(code)}`), loadLockers()])
    return order
  },
  admit: payload => api.post<BatchResult>("/operations/tickets/admit-batch", payload),
}, () => typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)
const { state, eligibleTickets, selectedTickets, canSubmit } = model
const allSelected = computed(() => eligibleTickets.value.length > 0 && selectedTickets.value.length === eligibleTickets.value.length)
const selectedAmount = computed(() => selectedTickets.value.reduce((sum, ticket) => sum + ticket.price_cents, 0))
const canOperate = computed(() => auth.role === "frontdesk" || auth.role === "admin")
const zoneShortages = computed(() => lockerGroups.value.filter(group => selectedTickets.value.filter(ticket => state.lockerZones[ticket.ticket_no] === group.zone).length > group.freeCount))
const manualLockerIds = computed(() => selectedTickets.value.map(ticket => state.lockerAssignments[ticket.ticket_no]).filter(Boolean))
const duplicateLocker = computed(() => new Set(manualLockerIds.value).size !== manualLockerIds.value.length)
const lockerAvailability = computed(() => lockerGroups.value.map(group => state.mode === "MANUAL"
  ? `${group.label} 空闲 ${group.freeCount} · 使用中 ${group.inUseCount}`
  : `${group.label}空闲 ${group.freeCount} 个`).join(" · "))
const submitDisabled = computed(() => !canOperate.value || !canSubmit.value || lockerLoading.value || !!lockerError.value
  || (state.mode === "AUTO" && zoneShortages.value.length > 0) || (state.mode === "MANUAL" && duplicateLocker.value))
const submitLabel = computed(() => state.busy
  ? (state.mode === "MANUAL" ? "正在核销并登记柜号…" : "正在核销并自动分柜…")
  : (state.mode === "MANUAL" ? `确认核销并登记柜号 ${selectedTickets.value.length} 张` : `确认核销并自动分柜 ${selectedTickets.value.length} 张`))
watch(() => state.results.length, count => { if (count > 0) { historyDate.value = todayLocal(); loadHistory() } })
onBeforeUnmount(model.dispose)
function statusLabel(status: string) { return ({ UNUSED: "待使用", USED: "已核销", VOID: "已失效", REFUNDED: "已退款" } as Record<string, string>)[status] || status }
</script>

<template>
  <PageHeader eyebrow="TICKET ADMISSION" title="票券核验" description="输入票券号或订单号，核对订单并逐票选择柜号后，统一确认核销。" />
  <div class="ticket-verification-page">
    <section class="panel ticket-verification-panel" aria-label="票券订单核验">
      <div class="panel-head"><h2>票券订单核验</h2><span>查询订单 · 勾选票券 · 手动选柜 / 自动分柜</span></div>
      <form class="ticket-order-lookup" @submit.prevent="model.lookup">
        <label>票券号 / 订单号 / 扫码内容
          <input v-model="state.code" :disabled="state.busy || state.lookupBusy" autocomplete="off" autofocus placeholder="输入票券号，或用扫码枪扫描" />
        </label>
        <button class="button secondary" :disabled="state.busy || state.lookupBusy || !state.code.trim()">{{ state.lookupBusy ? "查询中…" : "查询订单" }}</button>
      </form>
      <p v-if="state.error" class="form-error verification-message" role="alert">{{ state.error }}</p>
      <p v-if="state.notice" class="success-note verification-message" role="status">{{ state.notice }}</p>
      <p v-if="!state.order" class="hint lookup-hint">{{ state.lookupBusy ? '正在读取订单信息…' : '扫码或输入任意票券号，查询所属订单后勾选本次需要核销的票券。查询本身不会核销。' }}</p>
      <template v-else>
        <div class="ticket-order-columns">
          <section class="ticket-order-summary" aria-label="所属订单">
            <div class="order-heading"><h3>核对订单</h3><StatusBadge :status="state.order.status" /></div>
            <strong class="ticket-order-number">{{ state.order.order_no }}</strong>
            <div class="ticket-order-amount">¥{{ formatMoney(state.order.amount_cents) }}</div>
            <dl class="ticket-order-fields">
              <div><dt>所属会员</dt><dd>{{ state.order.member?.nickname ?? "—" }}<span v-if="state.order.member?.phone_masked" class="member-phone">{{ state.order.member.phone_masked }}</span></dd></div>
              <div><dt>购票预留电话</dt><dd>{{ state.order.contact_phone || '未预留' }}</dd></div>
              <div><dt>支付方式</dt><dd>{{ state.order.payment_method === 'WECHAT' ? '微信支付' : state.order.payment_method === 'BALANCE' ? '余额支付' : state.order.payment_method ?? '—' }}</dd></div>
              <div v-if="state.order.visit_date"><dt>入园日期</dt><dd>{{ state.order.visit_date }}</dd></div>
              <template v-if="state.order.day_type">
                <div><dt>票种使用规则</dt><dd>{{ state.order.day_type === 'HOLIDAY' ? '节假日票：周六、周日及后台配置节假日' : '工作日票：非节假日的周一至周五' }}</dd></div>
                <div><dt>有效期至</dt><dd>{{ formatDateTime(state.order.valid_until) }}</dd></div>
              </template>
            </dl>
            <details :key="state.order.order_no" class="ticket-order-details"><summary>订单详情</summary><p>创建 {{ formatDateTime(state.order.created_at) }}</p><p>支付 {{ formatDateTime(state.order.paid_at) }}</p></details>
            <p v-if="state.order.admission_error" class="form-error order-warning">{{ state.order.admission_error.message }}</p>
            <p v-if="state.order.refund_application?.status === 'PENDING'" class="form-error order-warning">退款审核中，当前订单禁止勾选核销。</p>
            <RouterLink v-if="state.order.order_type === 'PRIVATE' && canOperate" class="button secondary private-order-link" :to="{ path: '/rooms', query: { code: state.order.order_no } }">查看私汤票券并确认核验</RouterLink>
          </section>
          <section class="ticket-selection" aria-label="勾选票券与选择柜区">
            <div class="ticket-selection-heading">
              <div class="selection-heading-main"><h3>勾选票券与选择柜位</h3><span class="muted">{{ eligibleTickets.length }} 张可选</span></div>
              <div class="allocation-mode" role="group" aria-label="柜位分配方式">
                <button type="button" :class="['mode-button', state.mode === 'MANUAL' ? 'active' : '']" :disabled="state.busy || state.lookupBusy" @click="model.setMode('MANUAL')">手动选柜</button>
                <button type="button" :class="['mode-button', state.mode === 'AUTO' ? 'active' : '']" :disabled="state.busy || state.lookupBusy" @click="model.setMode('AUTO')">自动分柜</button>
              </div>
            </div>
            <template v-if="state.order.order_type === 'TICKET'">
              <div class="locker-availability"><span class="hint">{{ lockerLoading ? '正在读取柜位状态…' : lockerAvailability }}</span><button type="button" class="button secondary compact" :disabled="state.busy || state.lookupBusy || lockerLoading" @click="loadLockers">{{ lockerLoading ? '读取中…' : '刷新柜位' }}</button></div>
              <div class="ticket-table-wrap"><table class="ticket-table">
                <thead><tr><th class="ticket-check-column"><input type="checkbox" aria-label="全选可核销票券" :checked="allSelected" :indeterminate="selectedTickets.length > 0 && !allSelected" :disabled="!canOperate || state.busy || eligibleTickets.length === 0" @change="model.selectAll(($event.target as HTMLInputElement).checked)" /></th><th>票券号 / 类型</th><th>价格</th><th>状态</th><th>{{ state.mode === 'MANUAL' ? '本次柜号' : '本次柜区' }}</th></tr></thead>
                <tbody><tr v-for="ticket in state.order.tickets ?? []" :key="ticket.ticket_no">
                  <td><input v-model="state.selected" type="checkbox" :value="ticket.ticket_no" :aria-label="'选择票券 ' + ticket.ticket_no" :disabled="!canOperate || state.busy || !ticket.can_admit || ticket.status !== 'UNUSED' || state.order.status !== 'PAID' || state.order.refund_application?.status === 'PENDING'" /></td>
                  <td><span class="mono ticket-number">{{ ticket.ticket_no }}</span><span class="ticket-category">{{ ticket.category === 'ADULT' ? '成人票' : ticket.category === 'CHILD' ? '儿童票' : ticket.category }}</span></td>
                  <td>¥{{ formatMoney(ticket.price_cents) }}</td>
                  <td><span class="ticket-status" :data-status="ticket.status">{{ statusLabel(ticket.status) }}</span></td>
                  <td>
                    <select v-if="state.mode === 'MANUAL'" v-model="state.lockerAssignments[ticket.ticket_no]" :aria-label="'为票券 ' + ticket.ticket_no + ' 选择柜号'" :disabled="!canOperate || state.busy || lockerLoading || state.lookupBusy || !selectedTickets.some(selected => selected.ticket_no === ticket.ticket_no)">
                      <option value="">选择柜号</option>
                      <optgroup v-for="group in lockerGroups" :key="group.zone" :label="group.label">
                        <option v-for="locker in group.lockers" :key="locker.id" :value="locker.id" :disabled="locker.status !== 'FREE'">
                          {{ locker.number }} · {{ lockerStatusLabel(locker.status) }}
                        </option>
                      </optgroup>
                    </select>
                    <select v-else v-model="state.lockerZones[ticket.ticket_no]" :aria-label="'为票券 ' + ticket.ticket_no + ' 选择柜区'" :disabled="!canOperate || state.busy || lockerLoading || state.lookupBusy || !selectedTickets.some(selected => selected.ticket_no === ticket.ticket_no)">
                      <option value="">选择柜区</option>
                      <option v-for="group in lockerGroups" :key="group.zone" :value="group.zone">{{ group.label }}</option>
                    </select>
                  </td>
                </tr></tbody>
              </table></div>
              <p v-if="!state.order.tickets?.length" class="hint">该订单暂无票券，请核对支付及出票状态。</p>
              <p class="hint allocation-note">{{ state.mode === 'MANUAL' ? '勾选后为每张票选择具体柜号；下拉列表会显示空闲 / 使用中 / 停用，只有空闲柜可选。请选择与手牌系统一致的柜号，核销成功后该柜号记为本系统使用中。' : '勾选后为每张票选择柜区。确认核销时，各柜区从上次分配的柜号之后按编号顺序分配空闲柜，末尾后从头继续，成功后显示实际柜号。' }}</p>
              <p v-if="lockerError" class="form-error" role="alert">{{ lockerError }}</p>
              <p v-else-if="state.mode === 'MANUAL' && duplicateLocker" class="form-error">同一柜号不能分配给多张票券，请调整选择。</p>
              <p v-else-if="state.mode === 'AUTO' && !lockerLoading && zoneShortages.length" class="form-error">{{ zoneShortages.map(group => group.label).join('、') }}空闲柜位不足，请调整柜区或等待柜位释放，整批暂不核销。</p>
              <p v-else-if="!lockerLoading && lockerGroups.every(group => !group.freeCount)" class="hint">当前没有空闲柜位，可到手牌柜位页面查看状态。</p>
            </template>
            <p v-else class="hint">该订单不是公共票订单，私汤订单请到私汤核验页面处理。</p>
          </section>
        </div>
        <footer v-if="state.order.order_type === 'TICKET'" class="ticket-verification-footer">
          <label class="verification-reason">核验原因 / 记录<textarea v-model="state.reason" :disabled="state.busy" rows="2" maxlength="500" /></label>
          <div class="batch-summary">
            <div><strong>已选 {{ selectedTickets.length }} 张 · 票面金额 ¥{{ formatMoney(selectedAmount) }}</strong><p class="hint">只核销已勾选票券。任意一张状态不符，整批不核销；已核销票券不能再次选择。</p><p v-if="!canOperate" class="hint">当前账号仅可查询，前台或管理员账号才可核销。</p></div>
            <button type="button" class="button primary" :disabled="submitDisabled" @click="model.admit">{{ submitLabel }}</button>
          </div>
        </footer>
      </template>
    </section>

    <section class="panel" aria-label="核验记录">
      <div class="panel-head"><h2>核验记录</h2><span class="muted">按日期查询，刷新后仍保留</span></div>
      <div class="history-toolbar">
        <label>核销日期<input v-model="historyDate" type="date" @change="loadHistory" /></label>
        <button type="button" class="button secondary" :disabled="historyLoading" @click="loadHistory">{{ historyLoading ? "读取中…" : "查询" }}</button>
        <span class="muted">{{ historyDate }} 共核销 {{ historyTotal }} 张</span>
      </div>
      <p v-if="historyError" class="form-error">{{ historyError }}</p>
      <div v-else-if="historyLoading" class="data-state">正在读取核验记录…</div>
      <div v-else-if="!historyRecords.length" class="data-state">该日期暂无核销记录</div>
      <div v-else class="table-wrap history-table">
        <table>
          <thead><tr><th>核销时间</th><th>票券号</th><th>订单号</th><th>票种</th><th>金额</th><th>柜号</th><th>操作人</th></tr></thead>
          <tbody>
            <tr v-for="record in historyRecords" :key="record.admission_id">
              <td>{{ formatDateTime(record.admitted_at) }}</td>
              <td class="mono">{{ record.ticket_no }}</td>
              <td class="mono">{{ record.order_no }}</td>
              <td>{{ categoryLabel(record.category) }}</td>
              <td>¥{{ formatMoney(record.price_cents) }}</td>
              <td>{{ record.locker ? `${record.locker.zone === 'MALE' ? '男柜区' : '女柜区'} · ${record.locker.number}` : '—' }}</td>
              <td>{{ operatorLabel(record.operator) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.ticket-verification-page { margin: 0 var(--space-9) var(--space-8); display: grid; gap: var(--space-6); }
.ticket-verification-panel, .ticket-order-summary, .ticket-selection { min-width: 0; }
.ticket-verification-panel > .panel-head { flex-wrap: wrap; }
.ticket-order-lookup { display: flex; align-items: end; gap: var(--space-4); }
.ticket-order-lookup label, .verification-reason { display: grid; gap: var(--space-2); color: var(--muted); font-size: 12px; min-width: 0; }
.ticket-order-lookup label { flex: 1; }
.ticket-order-lookup .button { flex-shrink: 0; }
.verification-message { margin: var(--space-4) 0 0; }
.lookup-hint { margin: var(--space-5) 0 0; }
.ticket-order-columns { margin-top: var(--space-6); padding-top: var(--space-6); border-top: 1px solid var(--line); display: grid; grid-template-columns: minmax(0, .8fr) minmax(0, 1.8fr); gap: var(--space-6); }
.ticket-order-columns h3 { margin: 0; color: var(--green-dark); font-size: 15px; font-weight: 600; }
.order-heading, .ticket-selection-heading, .locker-availability { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); flex-wrap: wrap; }
.selection-heading-main { display: flex; align-items: center; gap: var(--space-3); flex-wrap: wrap; }
.allocation-mode { display: inline-flex; padding: 3px; border: 1px solid var(--line); border-radius: 8px; background: var(--neutral-soft); }
.mode-button { border: 0; background: transparent; color: var(--muted); padding: 7px 12px; border-radius: 6px; font-size: 12px; cursor: pointer; }
.mode-button.active { background: var(--surface); color: var(--green-dark); box-shadow: 0 1px 3px rgba(0,0,0,.08); font-weight: 600; }
.mode-button:disabled { opacity: .5; cursor: not-allowed; }
.ticket-order-number { display: block; margin-top: var(--space-4); font: 600 14px/1.6 var(--font-figures); overflow-wrap: anywhere; }
.ticket-order-amount { margin-top: var(--space-4); color: var(--green-dark); font: 600 25px var(--font-body); }
.ticket-order-fields { display: grid; gap: var(--space-4); margin: var(--space-5) 0; }
.ticket-order-fields dt { color: var(--muted); font-size: 12px; margin-bottom: var(--space-1); }
.ticket-order-fields dd { margin: 0; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.member-phone { display: block; }
.ticket-order-details { font-size: 12px; color: var(--muted); }
.ticket-order-details summary { cursor: pointer; }
.ticket-order-details p { margin: var(--space-3) 0 0; overflow-wrap: anywhere; }
.order-warning, .private-order-link { margin-top: var(--space-4); }
.private-order-link { display: inline-block; }
.ticket-selection { padding-left: var(--space-6); border-left: 1px solid var(--line); }
.locker-availability { margin: var(--space-4) 0; }
.locker-availability .hint { margin: 0; }
.ticket-table { width: 100%; table-layout: fixed; border-collapse: collapse; }
.ticket-table th, .ticket-table td { padding: var(--space-4) var(--space-2); overflow-wrap: anywhere; vertical-align: middle; }
.ticket-table .ticket-check-column { width: 30px; }
.ticket-table th:nth-child(2) { width: 30%; }
.ticket-table th:nth-child(3) { width: 14%; }
.ticket-table th:nth-child(4) { width: 17%; }
.ticket-table td select { width: 100%; min-width: 0; padding: var(--space-2); font-size: 12px; }
.ticket-table td select:disabled { opacity: .5; cursor: not-allowed; }
.ticket-number { display: block; font-size: 11px; }
.ticket-category { display: block; color: var(--muted); font-size: 12px; margin-top: var(--space-1); }
.ticket-status { display: inline-flex; white-space: nowrap; padding: var(--space-1) var(--space-2); border-radius: 6px; font-size: 11px; color: var(--muted); background: var(--neutral-soft); }
.ticket-status[data-status="UNUSED"] { color: var(--info); background: var(--info-soft); }
.ticket-status[data-status="VOID"], .ticket-status[data-status="REFUNDED"] { color: var(--danger); background: var(--danger-soft); }
.allocation-note { margin: var(--space-4) 0 0; }
.ticket-verification-footer { margin-top: var(--space-6); padding-top: var(--space-5); border-top: 1px solid var(--line); }
.verification-reason { margin-bottom: var(--space-5); }
.batch-summary { display: flex; align-items: center; justify-content: space-between; gap: var(--space-5); flex-wrap: wrap; }
.batch-summary > div { flex: 1; min-width: 200px; }
.batch-summary strong { font-size: 14px; }
.batch-summary .hint { margin: var(--space-2) 0 0; }
input[type="checkbox"] { width: 18px; height: 18px; padding: 0; accent-color: var(--accent); cursor: pointer; }
input[type="checkbox"]:disabled { cursor: not-allowed; }
.result-row { overflow-wrap: anywhere; }
.allocation-result { display: flex; gap: var(--space-3); flex-wrap: wrap; align-items: center; }
.allocation-result strong { color: var(--green-dark); }
.history-toolbar { display: flex; align-items: end; gap: var(--space-3); flex-wrap: wrap; margin-bottom: var(--space-4); }
.history-toolbar label { display: grid; gap: var(--space-2); }
.history-toolbar input { width: 180px; }
.history-table { max-height: 46vh; overflow: auto; }
.history-table td { font-size: 13px; }
@media (max-width: 1100px) {
  .ticket-order-columns { grid-template-columns: minmax(0, 1fr); }
  .ticket-order-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-4); }
  .ticket-selection { padding: var(--space-6) 0 0; border-left: 0; border-top: 1px solid var(--line); }
}
@media (max-width: 700px) {
  .ticket-verification-page { margin-inline: var(--space-5); }
  .ticket-order-lookup { flex-wrap: wrap; }
  .ticket-order-lookup label { flex-basis: 100%; }
  .batch-summary > .button { width: 100%; }
  .ticket-table thead { display: none; }
  .ticket-table tbody { display: grid; gap: var(--space-4); }
  .ticket-table tr { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; padding-bottom: var(--space-3); border-bottom: 1px solid var(--line); }
  .ticket-table td { border: 0; padding: var(--space-2) 0; }
  .ticket-table td:first-child { grid-row: 1 / 3; }
  .ticket-table td:nth-child(4) { grid-column: 2; }
  .ticket-table td:last-child { grid-column: 2 / -1; }
  .ticket-table td select { font-size: 16px; }
}
</style>
