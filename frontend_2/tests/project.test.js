import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { formatMoney } from "../src/utils/money.js"
import { resolveMediaUrl } from "../src/utils/media.js"

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const src = path.join(root, "src")
const read = (...parts) => fs.readFileSync(path.join(src, ...parts), "utf8")

test("dining home supports location switching, search and merchant discovery", () => {
  const page = read("pages", "room", "index.vue")
  assert.match(page, /<location-bar/)
  assert.match(page, /<wd-search/)
  assert.match(page, /cancel-txt="搜索"/)
  assert.match(page, /@search="commitSearch"/)
  assert.match(page, /@cancel="commitSearch"/)
  assert.match(page, /uni\.hideKeyboard/)
  const locationBar = read("components", "location-bar.vue")
  assert.match(locationBar, /\/dining\/rooms/)
  assert.match(locationBar, /filter\(\(room\) => room\.can_order === true\)/)
  assert.match(page, /\/dining\/merchants/)
  assert.match(page, /\/dining\/menu/)
  assert.match(page, /Promise\.allSettled/)
  assert.match(page, /goMerchant/)
  assert.match(page, /merchant-card/)
  assert.match(page, /hero-card/)
  assert.match(page, /v-if="!hasSearch" class="hero-card"[^>]*>\s*<image\b[^>]*src="\/static\/images\/hero-banner\.jpg"[^>]*mode="widthFix"[^>]*\/>\s*<\/view>/)
  assert.doesNotMatch(page, /featuredDish|feature-heading|feature-caption/)
})

test("merchant detail supports categories, cart quantities and checkout", () => {
  const page = read("pages", "merchant", "index.vue")
  assert.match(page, /dining-cart-state/)
  assert.match(page, /category-rail/)
  assert.match(page, /setItemQuantity/)
  assert.match(page, /clearCart/)
  assert.match(page, /goCheckout/)
  assert.match(page, /\/dining\/menu\?merchant_id=/)
  assert.doesNotMatch(page, /merchant-tabs|activeTab|merchant-info-panel|商家名称/)
})

test("checkout supports paying in both private-room and public-restaurant scenes", () => {
  const page = read("pages", "checkout", "index.vue")
  assert.match(page, /dining_scene: "PUBLIC_RESTAURANT"/)
  assert.match(page, /dining_scene: "PRIVATE_ROOM"/)
  assert.match(page, /fulfillment_target: "到店取餐"/)
  assert.match(page, /isPublicRestaurant/)
  assert.match(page, /公共餐厅/)
  assert.match(page, /\/dining\/orders/)
  assert.match(page, /payOrder/)
  assert.match(page, /\/wallet\/balance/)
  assert.match(page, /确认支付/)
  assert.match(page, /diningLocation\.canOrder/)
  assert.doesNotMatch(page, /公共餐厅待接入/)
  assert.doesNotMatch(page, /暂不能提交订单/)
})

test("location and cart stores keep scene and independent merchant carts", () => {
  const location = read("utils", "dining-store.js")
  assert.match(location, /PRIVATE_ROOM/)
  assert.match(location, /PUBLIC_RESTAURANT/)
  assert.match(location, /setPrivateRoom/)
  assert.match(location, /setPublicRestaurant/)

  const cart = read("utils", "dining-cart-state.js")
  assert.match(cart, /merchantId/)
  assert.match(cart, /useMerchantCart/)
  assert.match(cart, /cartSummaries/)
  assert.match(cart, /clearCart/)
  assert.match(cart, /cartTotalCents/)

  const bar = read("components", "location-bar.vue")
  assert.match(bar, /setPrivateRoom/)
  assert.match(bar, /setPublicRestaurant/)
  assert.match(bar, /公共餐厅/)
})

test("member and order pages expose real data states and retry actions", () => {
  const mine = read("pages", "mine", "index.vue")
  const orders = read("pages", "orders", "index.vue")
  const theme = read("styles", "theme.css")
  assert.match(mine, /\/members\/me/)
  assert.match(mine, /\/wallet\/balance/)
  assert.match(mine, /Promise\.allSettled/)
  assert.match(mine, /余额读取失败/)
  assert.match(mine, /member-header/)
  assert.match(mine, /<entry-grid/)
  assert.match(mine, /dining_order_filter/)
  assert.doesNotMatch(mine, /开发会员已明确绑定/)
  assert.match(orders, /errorMessage/)
  assert.match(orders, /@click="loadOrders"/)
  assert.match(orders, /去点餐/)
  assert.match(orders, /<wd-empty/)
  assert.match(orders, /order-filters/)
  assert.match(orders, /dining_order_filter/)
  assert.match(theme, /--sn-green: #1f5b4d/)
  assert.match(theme, /--sn-paper: #f7f5f0/)
  assert.match(theme, /--wot-primary-6: #1f5b4d/)
  const grid = read("components", "entry-grid.vue")
  assert.match(grid, /wd-icon/)
  assert.match(grid, /emit\('select'/)
})

test("dining media URLs support backend-relative and external images", () => {
  assert.equal(resolveMediaUrl(""), "")
  assert.equal(resolveMediaUrl("https://example.test/a.jpg"), "https://example.test/a.jpg")
  assert.match(resolveMediaUrl("/media/menu/a.jpg"), /\/media\/menu\/a\.jpg$/)
  assert.match(resolveMediaUrl("menu/a.jpg"), /\/media\/menu\/a\.jpg$/)
})

test("dining uni-app is independent and room-code based", () => {
  const pages = JSON.parse(read("pages.json"))
  assert.equal(pages.easycom.custom["^wd-(.*)"], "@wot-ui/ui/components/wd-$1/wd-$1.vue")
  assert.deepEqual(pages.pages.map((page) => page.path), [
    "pages/room/index",
    "pages/merchant/index",
    "pages/checkout/index",
    "pages/orders/index",
    "pages/mine/index",
    "pages/member-orders/index", "pages/member-orders/detail",
    "pages/wallet/index", "pages/wallet/transactions",
    "pages/member-service/index", "pages/account-info/index",
  ])
  assert.deepEqual(pages.tabBar.list.map((item) => item.pagePath), [
    "pages/room/index",
    "pages/orders/index",
    "pages/mine/index",
  ])
  assert.equal(pages.tabBar.list.find((item) => item.pagePath === "pages/mine/index").text, "我的")
  for (const item of pages.tabBar.list) {
    assert.ok(item.iconPath && fs.existsSync(path.join(src, item.iconPath)), `${item.pagePath} icon`)
    assert.ok(item.selectedIconPath && fs.existsSync(path.join(src, item.selectedIconPath)), `${item.pagePath} selected icon`)
  }
  for (const page of pages.pages) {
    assert.ok(fs.existsSync(path.join(src, `${page.path}.vue`)), `${page.path}.vue`)
  }
  assert.ok(!fs.existsSync(path.join(src, "pages", "login", "index.vue")))
  const manifest = JSON.parse(read("manifest.json"))
  const memberManifest = JSON.parse(fs.readFileSync(path.join(root, "..", "frontend_1", "src", "manifest.json"), "utf8"))
  const appid = manifest["mp-weixin"].appid
  assert.match(appid, /^wx[0-9a-f]{16}$/)
  assert.notEqual(appid, "touristappid")
  assert.notEqual(appid, memberManifest["mp-weixin"].appid)
  assert.equal(formatMoney(3800), "38.00")
})

test("dining banner and presentation fallback are packaged", () => {
  for (const asset of [
    "hero-banner.jpg",
    "dining-placeholder.png",
  ]) {
    assert.ok(fs.existsSync(path.join(src, "static", "images", asset)), asset)
  }
  const presentation = read("utils", "presentation.js")
  assert.match(presentation, /menuImage/)
  assert.match(presentation, /merchantCover/)
  assert.match(presentation, /merchantDescription/)
})
