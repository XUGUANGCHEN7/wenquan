// Exercise the built application with a fresh browser profile and the isolated API.
import assert from "node:assert/strict"
import { chromium } from "playwright-core"
import { build, preview } from "vite"

const [outDir, origin, orderNo, pickup, remark] = process.argv.slice(2)
const config = { logLevel: "error", build: { outDir } }
await build(config)
const site = await preview({
  ...config,
  preview: { host: "127.0.0.1", port: Number(new URL(origin).port), strictPort: true },
})
let browser
try {
  const channels = process.platform === "win32" ? ["msedge", "chrome"] : ["chrome"]
  for (const channel of channels) {
    try {
      browser = await chromium.launch({ channel, headless: true })
      break
    } catch (error) {
      if (channel === channels.at(-1)) throw error
    }
  }
  const page = await browser.newPage()
  page.setDefaultTimeout(10000)
  const errors = []
  page.on("pageerror", error => errors.push(error.message))
  await page.goto(origin)
  await page.getByRole("button", { name: /接单商家/ }).click()
  await page.getByRole("link", { name: "接单出餐" }).click()
  await page.waitForURL(origin + "/dining")
  const card = page.locator("article.order-card").filter({ hasText: orderNo })
  await card.getByText(remark, { exact: false }).waitFor()
  assert.ok((await card.innerText()).includes(pickup), "取餐号与顾客订单不符")
  for (const action of ["接单", "开始制作", "确认送达"]) {
    await card.getByRole("button", { name: action, exact: true }).click()
  }
  await card.getByText("已送达", { exact: true }).waitFor()
  assert.deepEqual(errors, [])
} finally {
  await browser?.close()
  await new Promise(resolve => site.httpServer.close(resolve))
}
