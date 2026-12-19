import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { parse, compileScript } from "@vue/compiler-sfc"
import { transformSync } from "esbuild"
import * as vue from "vue"
import { formatMoney } from "../src/utils/money.js"
import * as presentation from "../src/utils/presentation.js"

const merchants = [{ id: "A", name: "A店" }, { id: "B", name: "B店" }]
const products = merchants.map((merchant, index) => ({
  id: `dish-${merchant.id}`, merchant_id: merchant.id, name: `${merchant.name}的饭`,
  price_cents: (index + 1) * 1200, available: true, stock: null,
}))
let instance = 0
async function environment({ failPayment = false, scene = "PUBLIC_RESTAURANT" } = {}) {
  const saved = new Map()
  const urls = [], orders = [], errors = [], payments = [], alerts = []
  const location = vue.reactive({ scene, roomCode: "ROOM-01", roomNumber: "01", canOrder: true })
  let serverCanOrder = true
  globalThis.uni = {
    getStorageSync: key => saved.get(key),
    setStorageSync: (key, value) => saved.set(key, JSON.parse(JSON.stringify(value))),
    navigateTo: ({ url }) => urls.push(url), switchTab: ({ url }) => urls.push(url),
    navigateBack() {}, showToast() {},
    showModal() { throw new Error("Switching merchants must not ask to clear another cart") },
  }
  const cart = await import(`../src/utils/dining-cart-state.js?pages=${++instance}`)
  const api = {
    request: async (url, options) => {
      if (url === "/dining/merchants") return merchants
      if (url.startsWith("/dining/menu?")) return products.filter(item => item.merchant_id === url.split("=")[1])
      if (url === "/dining/orders") {
        orders.push(options.data)
        return { order_no: "test-order", pickup_no: "Q0123" }
      }
      if (url.startsWith("/dining/room-context/")) return { room_number: "01", can_order: true }
      throw new Error(`Unexpected request: ${url}`)
    },
    payOrder: async (...args) => {
      payments.push(args)
      if (failPayment) throw new Error("payment cancelled")
      return { fulfillment_status: "PENDING" }
    },
    showError: error => errors.push(error.message),
  }
  function page(name) {
    let load
    const { descriptor } = parse(fs.readFileSync(new URL(`../src/pages/${name}/index.vue`, import.meta.url), "utf8"))
    const code = transformSync(compileScript(descriptor, { id: name }).content, { format: "cjs", loader: "js" }).code
    const module = { exports: {} }
    new Function("require", "module", "exports", code)(dependency => {
      if (dependency === "vue") return vue
      if (dependency === "@dcloudio/uni-app") return { onLoad: callback => { load = callback } }
      if (dependency === "@wot-ui/ui") return { useDialog: () => ({ alert: async value => { alerts.push(value) } }) }
      if (dependency.endsWith("/dining-cart-state")) return cart
      if (dependency.endsWith("/api")) return api
      if (dependency.endsWith("/money")) return { formatMoney }
      if (dependency.endsWith("/presentation")) return presentation
      if (dependency.endsWith("/session")) return { getToken: () => "" }
      if (dependency.endsWith("/dining-store")) return {
        isPublicRestaurant: vue.ref(scene === "PUBLIC_RESTAURANT"),
        diningLocation: location,
        loadLocation() {},
        refreshDiningLocation: async () => {
          location.canOrder = scene === "PUBLIC_RESTAURANT" || serverCanOrder
          return location.canOrder
        },
      }
      return {}
    }, module, module.exports)
    const state = module.exports.default.setup({}, { expose() {} })
    return { state, load: options => load(options) }
  }
  return { cart, page, urls, orders, errors, payments, alerts, saved,
    suspendRoomDelivery: () => { serverCanOrder = false } }
}

test("both checkout scenes send the trimmed remark and show pickup number, only private rooms send utensils", async () => {
  for (const scene of ["PUBLIC_RESTAURANT", "PRIVATE_ROOM"]) {
    const e = await environment({ scene })
    e.cart.setItemQuantity(products[0], merchants[0], 1)
    const checkout = e.page("checkout")
    await checkout.load({ merchant_id: "A" })
    checkout.state.changeUtensils(1)
    checkout.state.remark.value = "  少辣，不放香菜  "
    await checkout.state.submit()
    assert.equal(e.orders[0].remark, "少辣，不放香菜")
    if (scene === "PRIVATE_ROOM") assert.equal(e.orders[0].utensils, 3)
    else assert.equal(Object.hasOwn(e.orders[0], "utensils"), false)
    assert.match(e.alerts[0].msg, /取餐号：Q0123/)
  }
})

test("stacked merchant pages keep their own quantities and checkout destinations", async () => {
  const e = await environment()
  const a = e.page("merchant"), b = e.page("merchant")
  await a.load({ merchant_id: "A" })
  await b.load({ merchant_id: "B" })
  await a.state.changeQuantity(products[0], 1)
  await a.state.changeQuantity(products[0], 1)
  assert.equal(b.state.showCartBar.value, false)
  assert.equal(b.state.quantityOf(products[0].id), 0)
  await b.state.changeQuantity(products[1], 1)
  assert.equal(a.state.cartCount.value, 2)
  assert.equal(a.state.cartTotal.value, "24.00")
  assert.equal(b.state.cartCount.value, 1)
  await a.state.goCheckout()
  await b.state.goCheckout()
  assert.deepEqual(e.urls, ["/pages/checkout/index?merchant_id=A", "/pages/checkout/index?merchant_id=B"])
  a.state.clearCartAndBack()
  assert.equal(a.state.cartCount.value, 0)
  assert.equal(b.state.cartCount.value, 1)
})

test("merchant blocks adding items and checkout when room delivery is suspended", async () => {
  const e = await environment({ scene: "PRIVATE_ROOM" })
  const merchant = e.page("merchant")
  await merchant.load({ merchant_id: "A" })
  await merchant.state.changeQuantity(products[0], 1)
  assert.equal(merchant.state.cartCount.value, 1)
  e.suspendRoomDelivery()
  await merchant.state.changeQuantity(products[0], 1)
  await merchant.state.goCheckout()
  assert.equal(merchant.state.cartCount.value, 1)
  assert.equal(merchant.state.showCartBar.value, false)
  assert.deepEqual(e.urls, [])
})

test("checkout submits only the selected merchant and payment clears only that cart", async () => {
  const e = await environment()
  e.cart.setItemQuantity(products[0], merchants[0], 2)
  e.cart.setItemQuantity(products[1], merchants[1], 3)
  const a = e.page("checkout"), b = e.page("checkout")
  await a.load({ merchant_id: "A" })
  await b.load({ merchant_id: "B" })
  assert.equal(a.state.merchantName.value, "A店")
  assert.equal(a.state.totalText.value, "24.00")
  assert.equal(b.state.totalText.value, "72.00")
  assert.deepEqual(a.state.items.value.map(item => item.id), [products[0].id])
  await a.state.submit()
  assert.deepEqual(e.orders[0].items, [{ menu_item_id: products[0].id, quantity: 2 }])
  assert.deepEqual(e.payments, [["test-order", "WECHAT"]])
  assert.equal(a.state.count.value, 0)
  assert.equal(b.state.count.value, 3)
  assert.equal(b.state.totalText.value, "72.00")
  assert.deepEqual(e.errors, [])
})

test("payment failure retains both carts; a checkout without a merchant cannot submit another shop", async () => {
  const e = await environment({ failPayment: true })
  e.cart.setItemQuantity(products[0], merchants[0], 2)
  e.cart.setItemQuantity(products[1], merchants[1], 3)
  const checkout = e.page("checkout")
  await checkout.load({ merchant_id: "A" })
  await checkout.state.submit()
  assert.deepEqual(e.errors, ["payment cancelled"])
  assert.deepEqual(e.saved.get("dining_order_nos"), ["test-order"])
  assert.equal(e.cart.cartCountFor("A"), 2)
  assert.equal(e.cart.cartCountFor("B"), 3)
  const empty = e.page("checkout")
  await empty.load({})
  assert.equal(empty.state.canPay.value, false)
  await empty.state.submit()
  assert.equal(e.orders.length, 1)
})
