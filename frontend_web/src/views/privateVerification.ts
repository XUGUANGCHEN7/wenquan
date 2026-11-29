import { computed, reactive, watch } from "vue"
import { normalizeCode, type TicketOrderLookup } from "./ticketVerification"

export interface PrivateResult { room_number: string; room_use_id?: string; status?: string; actual_end_at?: string | null; already_verified?: boolean }
export interface AssignmentOptions { rooms: { id: string; number: string }[]; actual_start: string; actual_end_at: string; cleaning_end_at: string }
export interface UseTimes { actual_start: string; actual_end: string }
export function createPrivateVerification(transport: { lookup(code: string): Promise<TicketOrderLookup>;
  availableRooms(bookingId: string, times: UseTimes): Promise<AssignmentOptions>;
  verify(payload: { code: string; request_id: string; reason: string; room_id: string } & UseTimes): Promise<PrivateResult> }, makeId: () => string = () => crypto.randomUUID()) {
  const state = reactive({ code: "", reason: "私汤订单前台核验并分房", selected: false, busy: false, lookupBusy: false,
    error: "", notice: "", order: null as TicketOrderLookup | null, result: null as PrivateResult | null, loadedCode: "",
    startAt: "", endAt: "", checkedTimes: "",
    rooms: [] as AssignmentOptions["rooms"], roomId: "", roomsBusy: false, roomError: "", assignment: null as AssignmentOptions | null })
  let generation = 0, roomsGeneration = 0, pending: { signature: string; id: string } | null = null
  const eligible = computed(() => state.order?.order_type === "PRIVATE" && state.order.status === "PAID"
    && state.order.private_booking?.booking_status === "CONFIRMED" && state.order.private_booking.voucher_status === "UNUSED"
    && !["PENDING", "APPROVED"].includes(state.order.refund_application?.status || ""))
  const timeError = computed(() => {
    const start = Date.parse(`${state.startAt}Z`), end = Date.parse(`${state.endAt}Z`)
    if (!state.startAt || !state.endAt || !Number.isFinite(start) || !Number.isFinite(end)) return "请填写使用开始和结束时间"
    return end <= start ? "结束时间必须晚于开始时间" : ""
  })
  const timesKey = () => JSON.stringify([state.startAt, state.endAt])
  const canConfirm = computed(() => eligible.value && state.selected && !state.busy && !state.lookupBusy && !state.roomsBusy
    && !timeError.value && state.checkedTimes === timesKey() && !state.roomError && state.rooms.some(room => room.id === state.roomId)
    && !!state.loadedCode && normalizeCode(state.code) === state.loadedCode)
  function resetRooms() {
    roomsGeneration++; state.rooms = []; state.roomId = ""; state.roomsBusy = false; state.roomError = ""; state.assignment = null; state.checkedTimes = ""
  }
  const stopTimes = watch(() => [state.startAt, state.endAt], () => { resetRooms(); state.selected = false; pending = null }, { flush: "sync" })
  const stop = watch(() => state.code, () => {
    generation++; state.order = null; state.selected = false; state.loadedCode = ""; state.lookupBusy = false;
    state.result = null; state.notice = ""; state.error = ""; pending = null; state.startAt = ""; state.endAt = ""; resetRooms()
  }, { flush: "sync" })
  function dispose() { generation++; roomsGeneration++; stop(); stopTimes() }
  async function refreshRooms() {
    resetRooms(); state.selected = false
    const bookingId = state.order?.private_booking?.booking_id, current = generation, roomRequest = roomsGeneration
    if (!eligible.value || !bookingId || timeError.value) return
    const times = { actual_start: state.startAt, actual_end: state.endAt }, checkedTimes = timesKey()
    state.roomsBusy = true
    try {
      const result = await transport.availableRooms(bookingId, times)
      if (current !== generation || roomRequest !== roomsGeneration) return
      state.rooms = result.rooms; state.assignment = result; state.checkedTimes = checkedTimes
    } catch (error) {
      if (current === generation && roomRequest === roomsGeneration) state.roomError = error instanceof Error ? error.message : "可用房间读取失败"
    } finally { if (current === generation && roomRequest === roomsGeneration) state.roomsBusy = false }
  }
  async function lookup() {
    const code = normalizeCode(state.code), current = ++generation
    state.order = null; state.selected = false; state.loadedCode = ""; state.error = ""; state.notice = ""
    state.result = null; state.startAt = ""; state.endAt = ""; resetRooms()
    if (!code) return
    state.lookupBusy = true
    try {
      const order = await transport.lookup(code)
      if (generation !== current) return
      state.order = order; state.loadedCode = code
      if (order.order_type !== "PRIVATE") state.error = "该订单不是私汤订单，请到票券核验页面查询"
      else if (eligible.value) {
        state.startAt = order.private_booking?.start_at?.slice(0, 16) || ""
        state.endAt = order.private_booking?.end_at?.slice(0, 16) || ""
        await refreshRooms()
      }
    } catch (error) { if (generation === current) state.error = error instanceof Error ? error.message : "订单查询失败" }
    finally { if (generation === current) state.lookupBusy = false }
  }
  async function confirm() {
    if (!canConfirm.value || !state.order) return
    const reason = state.reason.trim()
    if (!reason) { state.error = "请填写核验原因"; return }
    const times = { actual_start: state.startAt, actual_end: state.endAt }
    const code = state.order.order_no, roomId = state.roomId, signature = JSON.stringify([code, reason, roomId, times]), current = generation
    if (pending?.signature !== signature) pending = { signature, id: makeId() }
    state.busy = true; state.error = ""; state.notice = ""; state.result = null
    try {
      const result = await transport.verify({ code, request_id: pending.id, reason, room_id: roomId, ...times })
      if (generation !== current) return
      pending = null; state.code = ""; state.result = result; state.notice = "核验成功，已按所选时间绑定房间"
    } catch (error) {
      if (generation !== current) return
      const status = (error as { status?: number })?.status
      if (status && status >= 400 && status < 500) { pending = null; await lookup() }
      state.error = error instanceof Error ? error.message : "核验失败，请重新查询确认"
    } finally { state.busy = false }
  }
  return { state, eligible, canConfirm, timeError, lookup, refreshRooms, confirm, dispose }
}
