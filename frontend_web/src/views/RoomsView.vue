<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, toRefs } from "vue"
import { useRoute } from "vue-router"
import { createPrivateVerification, type AssignmentOptions } from "./privateVerification"
import { lookupVerificationOrder } from "./operations"
import { api } from "../api"
import type { RoomBoardItem } from "../api/types"
import { formatDateTime, formatMoney, statusText } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import CopyableValue from "../components/CopyableValue.vue"
import DataState from "../components/DataState.vue"
import StatusBadge from "../components/StatusBadge.vue"
import VerificationHistory from "../components/VerificationHistory.vue"
import { useAuthStore } from "../stores/auth"

interface VerifyPrivateResult { room_number: string; room_use_id: string; status: string; actual_end_at: string | null; already_verified: boolean }
interface PrivatePurchase { username: string; start_at: string; end_at: string; contact_phone: string | null }
interface PurchasePage { items: PrivatePurchase[]; total: number; page: number; page_size: number }

const rooms = ref<RoomBoardItem[]>([])
const editingCapacity = ref(false)
const targetTotal = ref<number | "">("")
const previousTotal = ref(0)
const capacityBusy = ref(false)
const capacityError = ref("")
const capacityNotice = ref("")
const loading = ref(true)
const error = ref("")
const notice = ref("")
const maintenanceRoom = ref("")
const maintenanceBusy = ref(false)
const maintenanceError = ref("")
const maintenanceReason = ref("前台调整房间维修状态")
const selectedMaintenanceRoom = computed(() => rooms.value.find(room => room.id === maintenanceRoom.value))
const purchases = ref<PrivatePurchase[]>([])
const purchasesTotal = ref(0)
const purchasePage = ref(1)
const purchaseBusy = ref(false)
const purchaseError = ref("")
const purchasePageSize = 20
let purchaseGeneration = 0
const route = useRoute()
const auth = useAuthStore()
const verification = createPrivateVerification({ lookup: lookupVerificationOrder,
  availableRooms: (id, times) => api.get<AssignmentOptions>(`/operations/rooms/bookings/${encodeURIComponent(id)}/available-rooms?${new URLSearchParams({ ...times })}`),
  verify: payload => api.post<VerifyPrivateResult>("/operations/rooms/verify-code", payload) }, requestId)
const { code: verifyCode, busy: verifyBusy, error: verifyError, notice: verifyNotice, result: verifyResult } = toRefs(verification.state)
const history = ref<{ refresh: () => Promise<void> } | null>(null)
onBeforeUnmount(() => { verification.dispose(); purchaseGeneration++ })
onMounted(() => {
  load(); loadPurchases()
  if (typeof route.query.code === "string") { verifyCode.value = route.query.code; verification.lookup() }
})

function requestId() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function formatUseTime(value: string | null | undefined) {
  return formatDateTime(value)
}

async function verifyPrivate() {
  await verification.confirm()
  if (verifyResult.value) await Promise.all([load(), loadPurchases(), history.value?.refresh()])
}

async function load() {
  loading.value = true
  error.value = ""
  try { rooms.value = await api.get<RoomBoardItem[]>("/operations/rooms/board") }
  catch (cause) { error.value = cause instanceof Error ? cause.message : "房态读取失败" }
  finally { loading.value = false }
}

async function finishUse(room: RoomBoardItem) {
  if (!room.room_use_id) return
  try {
    await api.post(`/operations/rooms/uses/${room.room_use_id}/finish`, { reason: "前台确认使用结束" })
    await Promise.all([load(), history.value?.refresh()])
  } catch (cause) { error.value = cause instanceof Error ? cause.message : "操作失败" }
}

function editCapacity() {
  previousTotal.value = rooms.value.length
  targetTotal.value = previousTotal.value
  capacityError.value = ""
  capacityNotice.value = ""
  editingCapacity.value = true
}

async function saveCapacity() {
  const total = targetTotal.value
  if (capacityBusy.value || typeof total !== "number" || !Number.isInteger(total) || total < 0 || total > 999) return
  capacityBusy.value = true
  capacityError.value = ""
  try {
    await api.put("/operations/rooms/capacity", { total, previous_total: previousTotal.value })
    editingCapacity.value = false
    capacityNotice.value = `已保存，私汤房共 ${total} 间。`
    await load()
    if (!selectedMaintenanceRoom.value) maintenanceRoom.value = ""
    if (verification.eligible.value) await verification.refreshRooms()
  } catch (cause) {
    capacityError.value = cause instanceof Error ? cause.message : "房间数量保存失败"
    await load()
    previousTotal.value = rooms.value.length
  } finally { capacityBusy.value = false }
}

async function setMaintenance(enabled: boolean) {
  const room = selectedMaintenanceRoom.value
  if (!room || maintenanceBusy.value) return
  maintenanceBusy.value = true; maintenanceError.value = ""; notice.value = ""
  try {
    await api.post(`/operations/rooms/${encodeURIComponent(room.id)}/maintenance`, {
      enabled, reason: maintenanceReason.value.trim() || (enabled ? "前台设为维修" : "前台取消维修"),
    })
    await load()
    if (verification.eligible.value) await verification.refreshRooms()
    notice.value = `${room.number} 号房${enabled ? '已设为维修' : '已取消维修'}`
  } catch (cause) { maintenanceError.value = cause instanceof Error ? cause.message : "维修状态修改失败" }
  finally { maintenanceBusy.value = false }
}

async function loadPurchases(page = purchasePage.value) {
  const generation = ++purchaseGeneration
  purchaseBusy.value = true; purchaseError.value = ""
  try {
    const result = await api.get<PurchasePage>(`/operations/rooms/purchases?page=${page}&page_size=${purchasePageSize}`)
    if (generation !== purchaseGeneration) return
    const lastPage = Math.max(1, Math.ceil(result.total / purchasePageSize))
    if (page > lastPage) { await loadPurchases(lastPage); return }
    purchases.value = result.items; purchasesTotal.value = result.total; purchasePage.value = result.page
  } catch (cause) {
    if (generation === purchaseGeneration) purchaseError.value = cause instanceof Error ? cause.message : "已购信息读取失败"
  } finally { if (generation === purchaseGeneration) purchaseBusy.value = false }
}
</script>

<template>
  <PageHeader eyebrow="PRIVATE ONSEN VERIFICATION" title="私汤核验与房态" description="扫描购票订单二维码或输入订单编号完成私汤核验；未支付、已使用或冲突订单不会被强行分房。" />
    <section class="panel private-verification-panel" aria-label="私汤订单核验">
      <div class="panel-head"><h2>私汤订单核验</h2><span>查询订单后核对信息并绑定房间</span></div>
      <form class="private-order-lookup" @submit.prevent="verification.lookup">
        <label>私汤订单二维码 / 订单号 / 票券号
          <input v-model="verifyCode" :disabled="verifyBusy || verification.state.lookupBusy" autocomplete="off" placeholder="聚焦后用扫码枪扫描，回车查询订单" />
        </label>
        <button class="button secondary lookup-order-button" :disabled="verifyBusy || verification.state.lookupBusy || !verifyCode.trim()">{{ verification.state.lookupBusy ? "正在查询订单…" : "查询订单" }}</button>
      </form>
      <p v-if="verifyError" class="form-error verification-message" role="alert">{{ verifyError }}</p>
      <p v-if="verifyNotice" class="success-note verification-message" role="status">{{ verifyNotice }}</p>
      <template v-if="verification.state.order">
        <div class="private-order-columns">
          <section class="private-order-summary" aria-label="所属订单">
            <div class="private-order-heading"><h3>核对订单</h3><StatusBadge :status="verification.state.order.status" /></div>
            <strong class="private-order-number">{{ verification.state.order.order_no }}</strong>
            <dl class="private-order-fields">
              <div><dt>订单金额</dt><dd class="private-order-amount">¥{{ formatMoney(verification.state.order.amount_cents) }}</dd></div>
              <div v-if="verification.state.order.private_booking"><dt>票券状态</dt><dd>{{ verification.state.order.private_booking.voucher_status === 'UNUSED' ? '待使用' : verification.state.order.private_booking.voucher_status === 'USED' ? '已核销' : '不可核销' }}</dd></div>
              <div><dt>所属会员</dt><dd>
                <CopyableValue :value="verification.state.order.member?.nickname" label="会员昵称" />
              </dd></div>
              <div><dt>预留电话</dt><dd>
                <CopyableValue :value="verification.state.order.private_booking?.contact_phone" label="预约预留电话" empty-text="未预留" />
              </dd></div>
              <template v-if="verification.state.order.private_booking">
                <div class="field-wide"><dt>预约时间</dt><dd>{{ formatDateTime(verification.state.order.private_booking.start_at) }} 至 {{ formatDateTime(verification.state.order.private_booking.end_at) }}</dd></div>
              </template>
            </dl>
            <details v-if="verification.state.order.private_booking" :key="verification.state.order.order_no" class="private-ticket-details">
              <summary>查看私汤票券号</summary><p class="mono">{{ verification.state.order.private_booking.ticket_no ?? '未签发' }}</p>
            </details>
            <p v-if="verification.state.order.refund_application?.status === 'PENDING'" class="form-error order-eligibility-note">退款审核中，暂停核销</p>
            <p v-else-if="verification.state.order.refund_application?.status === 'APPROVED'" class="form-error order-eligibility-note">退款已获批准，暂停核销</p>
            <p v-else-if="verification.state.order.status !== 'PAID'" class="form-error order-eligibility-note">订单尚未支付或已关闭，暂不可核销分房。</p>
            <p v-else-if="verification.state.order.private_booking?.voucher_status === 'USED'" class="hint order-eligibility-note">该票券已核销，可在下方历史核验记录中查询对应房间。</p>
          </section>
          <section class="private-room-selection" aria-label="使用时间与房间">
            <h3>使用时间与房间</h3>
            <div v-if="verification.eligible.value" class="form-stack">
              <div class="form-row">
                <label>开始时间（北京时间）<input v-model="verification.state.startAt" type="datetime-local" :readonly="auth.role !== 'admin'" :disabled="verifyBusy" @change="verification.refreshRooms" /></label>
                <label>结束时间（北京时间）<input v-model="verification.state.endAt" type="datetime-local" :readonly="auth.role !== 'admin'" :disabled="verifyBusy" @change="verification.refreshRooms" /></label>
              </div>
              <p class="hint">默认按票面时间录入，管理员可调整使用时间。调整后需重新选房；订单金额不自动调整。</p>
              <p v-if="verification.timeError.value" class="form-error">{{ verification.timeError.value }}</p>
              <div class="private-room-selection-head"><strong>选择绑定房间</strong><button type="button" class="button secondary compact" :disabled="verifyBusy || verification.state.roomsBusy" @click="verification.refreshRooms">{{ verification.state.roomsBusy ? '读取中…' : '刷新可用房间' }}</button></div>
              <label>可绑定房间
                <select v-model="verification.state.roomId" :disabled="verifyBusy || verification.state.roomsBusy || !verification.state.rooms.length">
                  <option value="">{{ verification.state.roomsBusy ? '正在读取可用房间…' : '请选择要绑定的房间' }}</option>
                  <option v-for="room in verification.state.rooms" :key="room.id" :value="room.id">{{ room.number }} 号房</option>
                </select>
              </label>
              <p v-if="verification.state.roomError" class="form-error">{{ verification.state.roomError }}</p>
              <p v-else-if="!verification.timeError.value && !verification.state.roomsBusy && !verification.state.rooms.length" class="form-error">当前没有可绑定的房间，请刷新或联系负责人处理。</p>
              <p v-if="verification.state.assignment" class="hint">本次使用：{{ formatUseTime(verification.state.assignment.actual_start) }} 至 {{ formatUseTime(verification.state.assignment.actual_end_at) }}。</p>
            </div>
            <p v-else class="hint">此订单当前不可核销分房；请先确认支付、票券使用状态及退款状态。</p>
          </section>
        </div>
        <footer v-if="verification.eligible.value" class="private-verification-footer">
          <label class="check-row"><input v-model="verification.state.selected" type="checkbox" :disabled="verifyBusy" /> 已核对本订单票券、使用时间及所选房间</label>
          <button type="button" class="button primary" :disabled="!verification.canConfirm.value" @click="verifyPrivate">{{ verifyBusy ? '正在核验并绑定房间…' : '确认核销并绑定房间' }}</button>
        </footer>
      </template>
      <div v-else-if="verifyResult" class="private-verification-success" role="status">
        <span class="muted">核销成功 · 已绑定房间</span><strong>{{ verifyResult.room_number }} 号房</strong>
        <p>{{ statusText(verifyResult.status || 'UNKNOWN') }} · 预计结束 {{ formatUseTime(verifyResult.actual_end_at) }}</p>
        <span class="mono">使用记录 {{ verifyResult.room_use_id }}</span>
      </div>
      <p v-else class="hint private-order-empty">{{ verification.state.lookupBusy ? '正在读取订单信息…' : '扫码或输入订单号查询，核对订单并选择房间后确认核销。' }}</p>
    </section>
  <DataState :loading="loading" :error="error" :empty="false" @retry="load">
    <section class="panel room-capacity-panel" aria-label="私汤房态">
      <div class="panel-head">
        <h2>私汤房态 · 共 {{ rooms.length }} 间</h2>
        <button v-if="auth.role === 'admin' && !editingCapacity" type="button" class="button secondary compact" @click="editCapacity">编辑房间数量</button>
      </div>
      <form v-if="editingCapacity && auth.role === 'admin'" class="capacity-form" @submit.prevent="saveCapacity">
        <label>房间总数量<input v-model.number="targetTotal" type="number" min="0" max="999" step="1" required :disabled="capacityBusy" /></label>
        <button class="button primary compact" :disabled="capacityBusy || targetTotal === previousTotal">{{ capacityBusy ? '正在保存…' : '保存数量' }}</button>
        <button type="button" class="button secondary compact" :disabled="capacityBusy" @click="editingCapacity = false">取消</button>
        <p v-if="typeof targetTotal === 'number' && targetTotal >= 0 && targetTotal < rooms.length" class="hint">将从最大房号开始移出 {{ rooms.length - targetTotal }} 间，保留历史记录。</p>
        <p v-if="capacityError" class="form-error" role="alert">{{ capacityError }}</p>
      </form>
      <p v-if="capacityNotice" class="success-note" role="status">{{ capacityNotice }}</p>
    </section>
    <div class="room-board">
      <article v-for="room in rooms" :key="room.id" class="room-tile" :data-status="room.status">
        <div class="room-tile-head"><strong>{{ room.number }}</strong><StatusBadge :status="room.status" /></div>
        <p>结束 {{ formatDateTime(room.actual_end_at) }}</p>
        <div class="tile-actions">
          <button v-if="room.room_use_id" class="mini-button" @click="finishUse(room)">结束使用</button>
        </div>
      </article>
    </div>
    <p v-if="notice" class="success-note">{{ notice }}</p>
    <section class="panel room-maintenance-panel" aria-label="房间维修">
      <div class="panel-head"><h2>房间维修</h2><span class="muted">手动设置 · 随时取消</span></div>
      <div class="form-stack">
        <label>选择维修房间<select v-model="maintenanceRoom" :disabled="maintenanceBusy"><option value="">请选择房间</option><option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.number }} 号房 · {{ statusText(room.status) }}</option></select></label>
        <label>维修备注<input v-model="maintenanceReason" maxlength="500" :disabled="maintenanceBusy" /></label>
        <p class="hint">设为维修后持续生效，取消维修后恢复房态，无需设置日期范围。</p>
        <p v-if="selectedMaintenanceRoom?.room_use_id" class="hint">该房间当前仍有使用记录，维修操作不会结束当前订单。</p>
        <p v-if="maintenanceError" class="form-error">{{ maintenanceError }}</p>
        <div class="maintenance-actions">
          <button type="button" class="button primary" :disabled="maintenanceBusy || !selectedMaintenanceRoom || selectedMaintenanceRoom.maintenance" @click="setMaintenance(true)">设为维修</button>
          <button type="button" class="button secondary" :disabled="maintenanceBusy || !selectedMaintenanceRoom?.maintenance" @click="setMaintenance(false)">取消维修</button>
        </div>
      </div>
    </section>
    <section class="panel private-purchases-panel" aria-label="已购私汤预约信息">
      <div class="panel-head"><h2>已购私汤预约信息</h2><button type="button" class="button secondary compact" :disabled="purchaseBusy" @click="loadPurchases()">刷新列表</button></div>
      <p class="hint">仅显示未核验预约，按预约开始时间从早到晚排序。</p>
      <DataState :loading="purchaseBusy" :error="purchaseError" :empty="!purchases.length" empty-text="暂无已购私汤预约信息" @retry="loadPurchases()">
        <div class="table-wrap"><table><thead><tr><th>用户名</th><th>预约时间</th><th>电话</th></tr></thead><tbody>
          <tr v-for="(item, index) in purchases" :key="index"><td>{{ item.username || '未设置用户名' }}</td><td>{{ formatDateTime(item.start_at) }} 至 {{ formatDateTime(item.end_at) }}</td><td>{{ item.contact_phone || '未预留' }}</td></tr>
        </tbody></table></div>
      </DataState>
      <div v-if="purchasesTotal > purchasePageSize" class="purchase-pagination"><button type="button" class="button secondary compact" :disabled="purchaseBusy || purchasePage <= 1" @click="loadPurchases(purchasePage - 1)">上一页</button><span>第 {{ purchasePage }} / {{ Math.ceil(purchasesTotal / purchasePageSize) }} 页</span><button type="button" class="button secondary compact" :disabled="purchaseBusy || purchasePage * purchasePageSize >= purchasesTotal" @click="loadPurchases(purchasePage + 1)">下一页</button></div>
    </section>
  </DataState>
  <!-- @vue-generic {import('../api/types').PrivateVerificationRecord} -->
  <VerificationHistory ref="history" class="private-history-panel" title="私汤历史核验记录" endpoint="/operations/rooms/verification-history" v-slot="{ items }">
    <table>
      <thead><tr><th>核验时间（北京时间）</th><th>订单号</th><th>预留手机号</th><th>房号</th><th>使用时段</th><th>使用状态</th></tr></thead>
      <tbody>
        <tr v-for="item in items" :key="item.id">
          <td>{{ formatDateTime(item.verified_at, "Asia/Shanghai") }}</td>
          <td class="mono">{{ item.order_no }}</td>
          <td class="mono">{{ item.contact_phone || "—" }}</td>
          <td>{{ item.room_number }}</td>
          <td>{{ formatUseTime(item.actual_start_at) }} 至 {{ formatUseTime(item.actual_end_at) }}</td>
          <td><StatusBadge :status="item.status" /></td>
        </tr>
      </tbody>
    </table>
  </VerificationHistory>
</template>

<style scoped>
.private-verification-panel, .private-history-panel, .room-maintenance-panel, .private-purchases-panel, .room-capacity-panel { margin: 0 var(--space-9) var(--space-6); min-width: 0; }
.room-capacity-panel .panel-head { margin-bottom: 0; flex-wrap: wrap; }
.capacity-form { display: flex; align-items: end; flex-wrap: wrap; gap: var(--space-3); margin-top: var(--space-4); }
.capacity-form label { display: grid; gap: var(--space-2); }
.capacity-form p { flex-basis: 100%; margin: 0; }
.private-verification-panel > .panel-head { flex-wrap: wrap; }
.maintenance-actions, .purchase-pagination { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); }
.purchase-pagination { justify-content: flex-end; margin-top: var(--space-4); color: var(--muted); font-size: 13px; }
.private-order-lookup { display: flex; align-items: end; gap: var(--space-4); }
.private-order-lookup label { flex: 1; min-width: 0; display: grid; gap: var(--space-2); color: var(--muted); font-size: 12px; }
.lookup-order-button { flex-shrink: 0; }
.verification-message { margin: var(--space-4) 0 0; }
.private-order-columns { margin-top: var(--space-6); padding-top: var(--space-6); border-top: 1px solid var(--line); display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: var(--space-7); }
.private-order-summary, .private-room-selection { min-width: 0; }
.private-order-columns h3 { margin: 0; color: var(--green-dark); font-size: 15px; font-weight: 600; }
.private-order-heading { display: flex; gap: var(--space-4); align-items: center; justify-content: space-between; }
.private-order-number { display: block; margin-top: var(--space-3); font: 600 14px/1.6 var(--font-figures); overflow-wrap: anywhere; }
.private-order-fields { margin: var(--space-5) 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-5) var(--space-4); }
.private-order-fields dt { color: var(--muted); font-size: 12px; margin-bottom: var(--space-2); }
.private-order-fields dd { margin: 0; font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.private-order-fields .private-order-amount { color: var(--green-dark); font-weight: 650; }
.field-wide { grid-column: 1 / -1; }
.private-ticket-details { color: var(--muted); font-size: 12px; }
.private-ticket-details summary { cursor: pointer; }
.private-ticket-details p { margin: var(--space-3) 0 0; }
.order-eligibility-note { margin: var(--space-4) 0 0; }
.private-room-selection { padding-left: var(--space-6); border-left: 1px solid var(--line); }
.private-room-selection > h3 { margin-bottom: var(--space-5); }
.private-room-selection .form-row > label { min-width: 0; }
.private-room-selection input { min-width: 0; }
.private-room-selection .hint, .private-room-selection .form-error { margin: 0; }
.private-room-selection-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3); color: var(--green-dark); font-size: 13px; }
.private-verification-footer { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-4); margin-top: var(--space-6); padding-top: var(--space-5); border-top: 1px solid var(--line); }
.private-verification-footer label { color: var(--muted); font-size: 12px; line-height: 1.6; }
.private-verification-footer input { flex-shrink: 0; }
.private-order-empty { margin: var(--space-5) 0 0; }
.private-verification-success { margin-top: var(--space-6); padding: var(--space-6); border-radius: 12px; color: var(--green-dark); background: var(--success-soft); }
.private-verification-success > strong { display: block; margin: var(--space-3) 0; font-size: 32px; }
.private-verification-success p { font-size: 14px; line-height: 1.6; }
@media (max-width: 1100px) {
  .private-order-columns { grid-template-columns: minmax(0, 1fr); gap: var(--space-6); }
  .private-room-selection { padding: var(--space-6) 0 0; border-left: 0; border-top: 1px solid var(--line); }
}
@media (max-width: 700px) {
  .private-verification-panel, .private-history-panel, .room-maintenance-panel, .private-purchases-panel, .room-capacity-panel { margin-inline: var(--space-5); }
  .private-order-lookup { flex-wrap: wrap; }
  .private-order-lookup label { flex-basis: 100%; }
  .private-verification-footer > button { width: 100%; }
}
</style>
