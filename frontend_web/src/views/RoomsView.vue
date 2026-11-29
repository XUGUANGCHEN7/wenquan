<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, toRefs } from "vue"
import { useRoute } from "vue-router"
import { createPrivateVerification, type AssignmentOptions } from "./privateVerification"
import type { TicketOrderLookup } from "./ticketVerification"
import { api } from "../api"
import type { RoomBoardItem } from "../api/types"
import { formatDateTime, formatMoney, statusText } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"
import StatusBadge from "../components/StatusBadge.vue"
import { useAuthStore } from "../stores/auth"

interface VerifyPrivateResult { room_number: string; room_use_id: string; status: string; actual_end_at: string | null; already_verified: boolean }
interface PrivatePurchase { username: string; start_at: string; end_at: string; contact_phone: string | null }
interface PurchasePage { items: PrivatePurchase[]; total: number; page: number; page_size: number }

const rooms = ref<RoomBoardItem[]>([])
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
const verification = createPrivateVerification({ lookup: code => api.get<TicketOrderLookup>(`/operations/orders/${encodeURIComponent(code)}`),
  availableRooms: (id, times) => api.get<AssignmentOptions>(`/operations/rooms/bookings/${encodeURIComponent(id)}/available-rooms?${new URLSearchParams({ ...times })}`),
  verify: payload => api.post<VerifyPrivateResult>("/operations/rooms/verify-code", payload) }, requestId)
const { code: verifyCode, busy: verifyBusy, error: verifyError, notice: verifyNotice, result: verifyResult } = toRefs(verification.state)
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
  if (verifyResult.value) await Promise.all([load(), loadPurchases()])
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
    await load()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : "操作失败" }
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
  <DataState :loading="loading" :error="error" :empty="false" @retry="load">
    <div class="private-verification-layout">
    <section class="panel private-verify-form">
      <div class="panel-head"><h2>私汤订单核验</h2></div>
      <form class="form-stack" @submit.prevent="verification.lookup">
        <label>私汤订单二维码 / 订单号 / 票券号
          <input v-model="verifyCode" :disabled="verifyBusy || verification.state.lookupBusy" autocomplete="off" placeholder="聚焦后用扫码枪扫描，回车查询订单" />
        </label>
        <p v-if="verifyError" class="form-error">{{ verifyError }}</p>
        <p v-if="verifyNotice" class="success-note">{{ verifyNotice }}</p>
        <button class="button primary lookup-order-button" :disabled="verifyBusy || verification.state.lookupBusy || !verifyCode.trim()">{{ verification.state.lookupBusy ? "正在查询所属订单…" : "查询所属订单 →" }}</button>
      </form>
    </section>
    <section class="panel private-order-panel" aria-label="所属订单">
      <div class="panel-head"><h2>所属订单</h2><span>核对订单 · 选择房间</span></div>
      <div v-if="verification.state.order" class="private-order-details">
        <div class="private-order-heading"><div><span class="muted">订单编号</span><strong class="private-order-number">{{ verification.state.order.order_no }}</strong></div><StatusBadge :status="verification.state.order.status" /></div>
        <div class="private-order-amount">¥{{ formatMoney(verification.state.order.amount_cents) }}</div>
        <dl class="private-order-fields">
          <div><dt>所属会员</dt><dd>{{ verification.state.order.member?.nickname ?? '—' }}</dd></div>
          <div><dt>预留电话</dt><dd>{{ verification.state.order.private_booking?.contact_phone || '未预留' }}</dd></div>
          <template v-if="verification.state.order.private_booking">
            <div><dt>预约日期</dt><dd>{{ verification.state.order.private_booking.visit_date }}</dd></div>
            <div><dt>票券状态</dt><dd>{{ verification.state.order.private_booking.voucher_status === 'UNUSED' ? '待使用' : verification.state.order.private_booking.voucher_status === 'USED' ? '已核销' : '不可核销' }}</dd></div>
            <div class="field-wide"><dt>预约时间</dt><dd>{{ formatDateTime(verification.state.order.private_booking.start_at) }} — {{ formatDateTime(verification.state.order.private_booking.end_at) }}</dd></div>
            <div class="field-wide"><dt>私汤票券号</dt><dd class="mono">{{ verification.state.order.private_booking.ticket_no ?? '未签发' }}</dd></div>
          </template>
        </dl>
        <template v-if="verification.state.order.private_booking">
          <p v-if="verification.state.order.refund_application?.status === 'PENDING'" class="form-error">退款审核中，暂停核销</p>
          <div v-if="verification.eligible.value" class="private-room-selection form-stack">
            <strong>本次使用时间</strong>
            <div class="form-row">
              <label>使用开始时间<input v-model="verification.state.startAt" type="datetime-local" :readonly="auth.role !== 'admin'" :disabled="verifyBusy" @change="verification.refreshRooms" /></label>
              <label>使用结束时间<input v-model="verification.state.endAt" type="datetime-local" :readonly="auth.role !== 'admin'" :disabled="verifyBusy" @change="verification.refreshRooms" /></label>
            </div>
            <p class="hint">默认按票面时间录入（北京时间），管理员可修改开始和结束时间。调整后需重新选房；订单金额不自动调整。</p>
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
            <p v-if="verification.state.assignment" class="hint">本次使用：{{ formatUseTime(verification.state.assignment.actual_start) }} — {{ formatUseTime(verification.state.assignment.actual_end_at) }}。</p>
            <label class="check-row"><input v-model="verification.state.selected" type="checkbox" :disabled="verifyBusy" /> 已核对本订单票券、使用时间及所选房间</label>
            <button type="button" class="button primary" :disabled="!verification.canConfirm.value" @click="verifyPrivate">{{ verifyBusy ? '正在核验并绑定房间…' : '确认核销并绑定房间' }}</button>
          </div>
          <p v-else class="hint">此订单当前不可核销分房；请先确认支付、票券使用状态及退款状态。</p>
        </template>
      </div>
      <div v-else-if="verifyResult" class="private-verification-success">
        <span class="muted">核销成功 · 已绑定房间</span><strong>{{ verifyResult.room_number }} 号房</strong>
        <p>{{ statusText(verifyResult.status || 'UNKNOWN') }} · 预计结束 {{ formatUseTime(verifyResult.actual_end_at) }}</p>
        <span class="mono">使用记录 {{ verifyResult.room_use_id }}</span>
      </div>
      <div v-else class="private-order-empty"><strong>查询后在此查看所属订单</strong><p>左侧扫码或输入订单号，点击“查询所属订单”。</p><span>核对票券并选择房间后，再确认核销。</span></div>
    </section>
    </div>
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
          <tr v-for="(item, index) in purchases" :key="index"><td>{{ item.username || '未设置用户名' }}</td><td>{{ formatDateTime(item.start_at) }} — {{ formatDateTime(item.end_at) }}</td><td>{{ item.contact_phone || '未预留' }}</td></tr>
        </tbody></table></div>
      </DataState>
      <div v-if="purchasesTotal > purchasePageSize" class="purchase-pagination"><button type="button" class="button secondary compact" :disabled="purchaseBusy || purchasePage <= 1" @click="loadPurchases(purchasePage - 1)">上一页</button><span>第 {{ purchasePage }} / {{ Math.ceil(purchasesTotal / purchasePageSize) }} 页</span><button type="button" class="button secondary compact" :disabled="purchaseBusy || purchasePage * purchasePageSize >= purchasesTotal" @click="loadPurchases(purchasePage + 1)">下一页</button></div>
    </section>
  </DataState>
</template>

<style scoped>
.private-verification-layout { margin: 0 34px 22px; display: grid; grid-template-columns: minmax(300px, .85fr) minmax(0, 1.15fr); gap: 22px; align-items: start; }
.room-maintenance-panel, .private-purchases-panel { margin: 0 34px 22px; }
.maintenance-actions, .purchase-pagination { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.purchase-pagination { justify-content: flex-end; margin-top: 16px; color: var(--muted); font-size: 13px; }
.private-verify-form, .private-order-panel { min-width: 0; }
.private-verify-form .panel-head { align-items: start; flex-wrap: wrap; }
.private-verify-form .hint, .private-room-selection .hint { margin: 0; }
.private-verify-form .success-note { margin: 0; }
.lookup-order-button { min-height: 48px; font-size: 15px; }
.private-order-heading { display: flex; gap: 14px; align-items: start; justify-content: space-between; }
.private-order-heading > div { min-width: 0; }
.private-order-number { display: block; margin-top: 7px; font: 600 16px/1.6 Consolas, monospace; overflow-wrap: anywhere; }
.private-order-amount { margin-top: 16px; color: var(--green-dark); font: 600 30px Georgia, serif; }
.private-order-fields { margin: 20px 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.private-order-fields dt { color: var(--muted); font-size: 12px; margin-bottom: 6px; }
.private-order-fields dd { margin: 0; font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.private-order-fields .mono { font-size: 12px; }
.field-wide { grid-column: 1 / -1; }
.private-room-selection { padding-top: 18px; border-top: 1px solid var(--line); }
.private-room-selection-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; color: var(--green-dark); font-size: 15px; }
.private-order-empty { min-height: 260px; padding: 44px 16px; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; border: 1px dashed #c5d8d0; border-radius: 12px; background: #f5f9f6; }
.private-order-empty strong { color: var(--green-dark); font-size: 17px; }
.private-order-empty p, .private-order-empty span { margin: 12px 0 0; color: #65766e; font-size: 13px; line-height: 1.8; }
.private-verification-success { padding: 32px 18px; border-radius: 12px; color: var(--green-dark); background: #edf7f2; }
.private-verification-success > strong { display: block; margin: 12px 0; font-size: 32px; }
.private-verification-success p { font-size: 14px; line-height: 1.6; }
@media (max-width: 1050px) { .private-verification-layout { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 700px) { .private-verification-layout, .room-maintenance-panel, .private-purchases-panel { margin-inline: 18px; } }
</style>
