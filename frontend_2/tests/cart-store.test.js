import test from "node:test"
import assert from "node:assert/strict"
import { ref } from "vue"

let instance = 0
async function store(saved = new Map()) {
  globalThis.uni = {
    getStorageSync: key => saved.get(key),
    setStorageSync: (key, value) => saved.set(key, JSON.parse(JSON.stringify(value))),
  }
  const state = await import(`../src/utils/dining-cart-state.js?test=${++instance}`)
  state.loadCart()
  return state
}
const rice = { id: "rice", merchant_id: "A", price_cents: 3800, name: "饭" }
const tea = { id: "tea", merchant_id: "A", price_cents: 1600, name: "茶" }
const otherRice = { ...rice, merchant_id: "B", price_cents: 1200 }

test("merchant carts independently retain quantities, integer totals and clearing", async () => {
  const s = await store()
  s.setItemQuantity(rice, { name: "A店" }, 2)
  s.setItemQuantity(tea, { name: "A店" }, 1)
  assert.equal(s.setItemQuantity(otherRice, { name: "B店" }, 3).ok, true)
  const id = ref("A")
  const selected = s.useMerchantCart(id)
  const b = s.useMerchantCart("B")
  assert.equal(selected.cartTotalCents.value, 9200)
  assert.equal(selected.cartCount.value, 3)
  assert.equal(b.cartTotalCents.value, 3600)
  assert.equal(b.quantityOf("rice"), 3)
  id.value = "B"
  assert.equal(selected.cartTotalCents.value, 3600)
  id.value = "A"
  assert.equal(selected.quantityOf("rice"), 2)
  s.setItemQuantity(tea, { name: "A店" }, 0)
  assert.equal(selected.cartTotalCents.value, 7600)
  s.clearCart("A")
  assert.equal(selected.cartCount.value, 0)
  assert.equal(b.cartCount.value, 3)
  assert.equal(s.totalCartCount.value, 3)
})

test("all merchant carts survive restart and removing the final item only clears its shop", async () => {
  const saved = new Map()
  let s = await store(saved)
  s.setItemQuantity(rice, { name: "A店" }, 2)
  s.setItemQuantity(otherRice, { name: "B店" }, 1)
  s = await store(saved)
  assert.equal(s.useMerchantCart("A").quantityOf("rice"), 2)
  assert.equal(s.useMerchantCart("B").quantityOf("rice"), 1)
  assert.equal(s.cartSummaries.value.length, 2)
  s.setItemQuantity(otherRice, { name: "B店" }, 0)
  assert.equal(s.cartSummaries.value.length, 1)
  assert.equal(s.useMerchantCart("A").cartTotalCents.value, 7600)
  assert.equal(s.useMerchantCart("B").cartTotalCents.value, 0)
})

test("legacy single-merchant selections migrate without losing the original cart", async () => {
  const saved = new Map([["dining_cart", {
    merchantId: "A", merchantName: "A店", items: { rice: { product: rice, quantity: 2 } },
  }]])
  const s = await store(saved)
  assert.equal(s.useMerchantCart("A").cartTotalCents.value, 7600)
  s.setItemQuantity(otherRice, { name: "B店" }, 1)
  const restarted = await store(saved)
  assert.equal(restarted.useMerchantCart("A").quantityOf("rice"), 2)
  assert.equal(restarted.useMerchantCart("B").quantityOf("rice"), 1)
})

test("cart restore rejects cross-merchant and malformed lines; quantities remain bounded", async () => {
  const s = await store(new Map([["dining_cart", { version: 2, carts: {
    A: { merchantId: "A", merchantName: "A店", items: {
      bad: { product: otherRice, quantity: 1 },
      fractional: { product: { ...rice, id: "fractional" }, quantity: 1.5 },
    } },
  } }]]))
  assert.equal(s.useMerchantCart("A").cartCount.value, 0)
  s.setItemQuantity(rice, { name: "A店" }, 100)
  assert.equal(s.useMerchantCart("A").quantityOf("rice"), 50)
  s.setItemQuantity(rice, { name: "A店" }, -1)
  assert.equal(s.useMerchantCart("A").quantityOf("rice"), 0)
})
