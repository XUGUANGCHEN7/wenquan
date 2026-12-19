import { expect, it } from "vitest"
import { configUpdatePayload, isVisiblePriceConfig } from "./priceConfig"

it("keeps the deposit out of price settings even when the API returns it", () => {
  expect(isVisiblePriceConfig({ key: "deposit_amount_cents", value: 10000, description: "" })).toBe(false)
})

it.each([
  ["private_slot_price_cents", "私汤基础价"],
  ["ticket_weekday_cents", "工作日成人票"],
  ["ticket_weekday_child_cents", "工作日儿童、老人票"],
  ["ticket_weekend_cents", "节假日成人票"],
  ["ticket_holiday_child_cents", "节假日儿童、老人票"],
])("sends cents and a nonempty audit description for %s", (key, label) => {
  const item = { key, value: 2900, description: "" }
  expect(isVisiblePriceConfig(item)).toBe(true)
  expect(configUpdatePayload(item, "30.05")).toEqual({ value: 3005, description: label })
})

it("preserves custom descriptions and handles whitespace in old records", () => {
  const item = { key: "ticket_weekday_cents", value: 2900, description: "工作日票价（分）" }
  expect(configUpdatePayload(item, "0")).toEqual({ value: 0, description: item.description })
  expect(configUpdatePayload({ ...item, description: "  " }, "29").description).toBe("工作日成人票")
  expect(() => configUpdatePayload(item, "29.999")).toThrow("最多保留两位小数")
})
