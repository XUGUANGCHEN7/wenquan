import { api } from "../api"
import type { Exceptions } from "../api/types"
import type { TicketOrderLookup } from "./ticketVerification"

export async function loadExceptions(): Promise<Exceptions> {
  const data = await api.get<Exceptions>("/operations/exceptions")
  return {
    ...data,
    // 退款列表没有订单类型。后端为手牌押金退款生成 DR- 前缀的退款号。
    refunds: data.refunds.filter(item => !item.refund_no.startsWith("DR-")),
    paid_exceptions: data.paid_exceptions.filter(item => item.order_type !== "DEPOSIT"),
  }
}

export async function lookupVerificationOrder(code: string): Promise<TicketOrderLookup> {
  const order = await api.get<TicketOrderLookup>(`/operations/orders/${encodeURIComponent(code)}`)
  if (order.order_type === "DEPOSIT") throw new Error("该订单不支持核验，请核对订单号")
  return order
}
