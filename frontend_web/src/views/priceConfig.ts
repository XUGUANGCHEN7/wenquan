import { parseYuanToCents } from "../utils/format"

export interface Config { key: string; value: number; description: string }

export const configLabels: Record<string, string> = {
  private_slot_price_cents: "私汤基础价",
  ticket_weekday_cents: "工作日成人票",
  ticket_weekday_child_cents: "工作日儿童、老人票",
  ticket_weekend_cents: "节假日成人票",
  ticket_holiday_child_cents: "节假日儿童、老人票",
}

const hiddenConfigKeys = new Set(["deposit_amount_cents", "extension_price_cents", "extension_minutes", "ticket_child_cents"])

export function isVisiblePriceConfig(item: Config) {
  return !item.key.startsWith("business_") && !hiddenConfigKeys.has(item.key)
}

export function configLabel(item: Config) {
  return configLabels[item.key] ?? "其他配置项"
}

export function isMoneyConfig(item: Config) {
  return item.key.endsWith("_cents")
}

export function configUpdatePayload(item: Config, draft: string) {
  const value = isMoneyConfig(item) ? parseYuanToCents(draft) : Number(draft)
  if (value === null) throw new Error("请输入非负金额，最多保留两位小数")
  if (!Number.isInteger(value) || value < 0) throw new Error("请输入非负整数")

  // 配置说明也用于审计。保留已有说明，旧数据缺少说明时使用项目名称。
  const description = item.description?.trim() ? item.description : configLabel(item)
  return { value, description }
}
