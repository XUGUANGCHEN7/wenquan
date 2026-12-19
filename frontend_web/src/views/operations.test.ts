import { afterEach, expect, it, vi } from "vitest"
import { api } from "../api"
import { loadExceptions, lookupVerificationOrder } from "./operations"

afterEach(() => { vi.restoreAllMocks() })

it("excludes deposit orders and refunds from both exception views", async () => {
  const refund = { refund_no: "RO-TK01", status: "ACCEPTED", amount_cents: 2900 }
  const order = { order_no: "FO01", order_type: "FOOD", amount_cents: 1500, status: "EXCEPTION" }
  const conflicts = [{ id: "booking1", order_id: "P1", status: "CONFLICT" }]
  vi.spyOn(api, "get").mockResolvedValue({
    refunds: [refund, { ...refund, refund_no: "DR-dep01" }],
    paid_exceptions: [order, { ...order, order_no: "D1", order_type: "DEPOSIT" }],
    room_conflicts: conflicts, food_delivery: [], device_unknown: [],
  })
  expect(await loadExceptions()).toEqual({
    refunds: [refund], paid_exceptions: [order],
    room_conflicts: conflicts, food_delivery: [], device_unknown: [],
  })
})

it("keeps deposit details out of verification while allowing ticket and room orders", async () => {
  const get = vi.spyOn(api, "get")
  get.mockResolvedValueOnce({ order_type: "DEPOSIT" })
  await expect(lookupVerificationOrder("D1")).rejects.toThrow("不支持核验")
  for (const type of ["TICKET", "PRIVATE"]) {
    const order = { order_type: type, order_no: "order-1" }
    get.mockResolvedValueOnce(order)
    await expect(lookupVerificationOrder(order.order_no)).resolves.toEqual(order)
  }
})
