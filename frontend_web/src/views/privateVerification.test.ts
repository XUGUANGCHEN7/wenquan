import { it, expect } from "vitest"
import { createPrivateVerification } from "./privateVerification"
import type { TicketOrderLookup } from "./ticketVerification"

const choices = { rooms: [{ id: "room-03", number: "03" }, { id: "room-04", number: "04" }],
  actual_start: "2026-11-29T10:00:00", actual_end_at: "2026-11-29T12:00:00", cleaning_end_at: "2026-11-29T12:30:00" }
const ticketTimes = { start_at: "2026-11-29T10:00:00", end_at: "2026-11-29T12:00:00" }

it("private scans only query; explicit selection is required to verify the same order", async () => {
  let calls = 0
  const order: TicketOrderLookup = { order_no: "PRIVATE1", order_type: "PRIVATE", status: "PAID", amount_cents: 12000,
    payment_method: "WECHAT", created_at: "", paid_at: "", member: null,
    private_booking: { booking_id: "b1", ticket_no: "PV-b1", voucher_status: "UNUSED", booking_status: "CONFIRMED", visit_date: "2026-11-29", ...ticketTimes } }
  let payload: unknown
  const model = createPrivateVerification({ lookup: async () => structuredClone(order), availableRooms: async () => structuredClone(choices),
    verify: async value => { calls++; payload = value; return { room_number: "03" } } }, () => "request-1")
  model.state.code = "PRIVATE1"
  await model.lookup()
  await model.confirm()
  expect(calls).toBe(0)
  model.state.selected = true
  expect(model.canConfirm.value).toBe(false)
  model.state.roomId = "room-03"
  expect(model.canConfirm.value).toBe(true)
  model.state.code = "PRIVATE2"
  expect(model.canConfirm.value).toBe(false)
  await model.lookup()
  model.state.selected = true
  model.state.roomId = "room-03"
  await model.confirm()
  expect(calls).toBe(1)
  expect(payload).toEqual({ code: "PRIVATE1", request_id: "request-1", reason: "私汤订单前台核验并分房", room_id: "room-03", actual_start: "2026-11-29T10:00", actual_end: "2026-11-29T12:00" })
  model.dispose()
})

it("used, unpaid and refund-pending private orders cannot be selected for verification", async () => {
  for (const fields of [{ status: "PENDING" }, { refund_application: { status: "PENDING" } }, { private_booking: { voucher_status: "USED", booking_status: "IN_USE" } }]) {
    const order = { order_no: "P1", order_type: "PRIVATE", status: "PAID", private_booking: { voucher_status: "UNUSED", booking_status: "CONFIRMED" }, ...fields } as TicketOrderLookup
    const model = createPrivateVerification({ lookup: async () => order,
      availableRooms: async () => { throw Error("must not query rooms") }, verify: async () => { throw Error("must not call") } })
    model.state.code = "P1"; await model.lookup(); model.state.selected = true
    expect(model.canConfirm.value).toBe(false)
    model.dispose()
  }
})

it("a failed room query blocks confirmation and refresh clears any stale room selection", async () => {
  const order = { order_no: "P1", order_type: "PRIVATE", status: "PAID", private_booking: {
    booking_id: "b1", voucher_status: "UNUSED", booking_status: "CONFIRMED", ...ticketTimes,
  } } as TicketOrderLookup
  let fail = true
  const model = createPrivateVerification({ lookup: async () => order, availableRooms: async () => {
    if (fail) throw Error("房间查询失败")
    return structuredClone(choices)
  }, verify: async () => { throw Error("must not verify") } })
  model.state.code = "P1"; await model.lookup()
  model.state.selected = true; model.state.roomId = "room-03"
  expect(model.canConfirm.value).toBe(false)
  expect(model.state.roomError).toBe("房间查询失败")
  fail = false; await model.refreshRooms()
  expect(model.state.roomId).toBe("")
  expect(model.state.selected).toBe(false)
  model.state.roomId = "room-missing"; model.state.selected = true
  expect(model.canConfirm.value).toBe(false)
  model.dispose()
})

it("a late availability response cannot attach rooms to a different scanned order", async () => {
  let release: (value: typeof choices) => void = () => {}
  const order = { order_no: "P1", order_type: "PRIVATE", status: "PAID", private_booking: {
    booking_id: "b1", voucher_status: "UNUSED", booking_status: "CONFIRMED", ...ticketTimes,
  } } as TicketOrderLookup
  const model = createPrivateVerification({ lookup: async () => order,
    availableRooms: () => new Promise(resolve => { release = resolve }), verify: async () => ({ room_number: "03" }) })
  model.state.code = "P1"
  const pending = model.lookup()
  await Promise.resolve()
  model.state.code = "P2"
  release(choices); await pending
  expect(model.state.rooms).toEqual([])
  expect(model.state.order).toBeNull()
  expect(model.canConfirm.value).toBe(false)
  model.dispose()
})

it("uses ticket times by default and changing time invalidates rooms until checked again", async () => {
  const order = { order_no: "P1", order_type: "PRIVATE", status: "PAID", private_booking: {
    booking_id: "b1", voucher_status: "UNUSED", booking_status: "CONFIRMED", ...ticketTimes,
  } } as TicketOrderLookup
  const queries: unknown[] = [], payloads: unknown[] = []
  const model = createPrivateVerification({ lookup: async () => order,
    availableRooms: async (_id, times) => { queries.push(times); return structuredClone(choices) },
    verify: async payload => { payloads.push(payload); return { room_number: "04" } } })
  model.state.code = "P1"; await model.lookup()
  expect(model.state.startAt).toBe("2026-11-29T10:00")
  expect(model.state.endAt).toBe("2026-11-29T12:00")
  expect(queries[0]).toEqual({ actual_start: "2026-11-29T10:00", actual_end: "2026-11-29T12:00" })
  model.state.roomId = "room-03"; model.state.selected = true
  model.state.endAt = "2026-11-29T15:30"
  expect(model.canConfirm.value).toBe(false)
  expect(model.state.roomId).toBe("")
  await model.refreshRooms()
  expect(queries[1]).toEqual({ actual_start: "2026-11-29T10:00", actual_end: "2026-11-29T15:30" })
  model.state.roomId = "room-04"; model.state.selected = true
  await model.confirm()
  expect(payloads[0]).toMatchObject({ room_id: "room-04", actual_start: "2026-11-29T10:00", actual_end: "2026-11-29T15:30" })
  model.dispose()
})

it("does not query rooms or verify when the chosen end precedes the start", async () => {
  let queries = 0, verified = false
  const order = { order_no: "P1", order_type: "PRIVATE", status: "PAID", private_booking: {
    booking_id: "b1", voucher_status: "UNUSED", booking_status: "CONFIRMED", ...ticketTimes,
  } } as TicketOrderLookup
  const model = createPrivateVerification({ lookup: async () => order,
    availableRooms: async () => { queries++; return structuredClone(choices) },
    verify: async () => { verified = true; return { room_number: "03" } } })
  model.state.code = "P1"; await model.lookup()
  model.state.endAt = "2026-11-29T09:00"; await model.refreshRooms()
  model.state.roomId = "room-03"; model.state.selected = true; await model.confirm()
  expect(queries).toBe(1)
  expect(verified).toBe(false)
  expect(model.canConfirm.value).toBe(false)
  model.dispose()
})
