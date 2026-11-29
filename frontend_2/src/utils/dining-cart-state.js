import { computed, reactive, unref } from "vue"

const CART_KEY = "dining_cart"
const MAX_QUANTITY = 50

const carts = reactive(Object.create(null))
let ready = false

function readCart(merchantId) {
  return carts[merchantId] || { merchantId, merchantName: "", items: {} }
}

export function useMerchantCart(merchantId) {
  // Each page keeps its own selector: stacked merchant/checkout pages cannot
  // change another page's active shop by switching a global merchant pointer.
  const cart = computed(() => readCart(String(unref(merchantId) || "")))
  const cartLines = computed(() => Object.values(cart.value.items))
  const cartCount = computed(() => cartLines.value.reduce((sum, line) => sum + line.quantity, 0))
  const cartTotalCents = computed(() => cartLines.value.reduce(
    (total, line) => total + line.product.price_cents * line.quantity, 0,
  ))
  const quantityOf = itemId => cart.value.items[itemId]?.quantity || 0
  return { cart, cartLines, cartCount, cartTotalCents, quantityOf }
}

export function cartCountFor(merchantId) {
  return Object.values(readCart(merchantId).items).reduce((sum, line) => sum + line.quantity, 0)
}

export const cartSummaries = computed(() => Object.values(carts).map(cart => ({
  merchantId: cart.merchantId,
  merchantName: cart.merchantName,
  count: cartCountFor(cart.merchantId),
})).filter(cart => cart.count > 0))
export const totalCartCount = computed(() => cartSummaries.value.reduce((sum, cart) => sum + cart.count, 0))

export function loadCart() {
  if (ready) return
  const stored = uni.getStorageSync(CART_KEY)
  const records = stored?.version === 2 && stored.carts && typeof stored.carts === "object"
    ? Object.entries(stored.carts) : stored?.merchantId ? [[stored.merchantId, stored]] : []
  for (const [merchantId, saved] of records) {
    if (!saved || !merchantId || saved.merchantId !== merchantId || !saved.items || typeof saved.items !== "object") continue
    const restored = { merchantId, merchantName: typeof saved.merchantName === "string" ? saved.merchantName : "", items: Object.create(null) }
    for (const line of Object.values(saved.items)) {
      const product = line?.product
      if (!product?.id || product.merchant_id !== merchantId || !Number.isInteger(product.price_cents)
        || product.price_cents < 0 || !Number.isInteger(line.quantity) || line.quantity <= 0) continue
      restored.items[product.id] = { product: { ...product }, quantity: Math.min(line.quantity, MAX_QUANTITY) }
    }
    if (Object.keys(restored.items).length) carts[merchantId] = restored
  }
  ready = true
  if (stored) persistCart()
}

export function setItemQuantity(product, merchant, quantity) {
  loadCart()
  const merchantId = product?.merchant_id
  if (!merchantId || !product.id || !Number.isInteger(product.price_cents) || product.price_cents < 0) return { ok: false }
  const max = Math.max(0, Math.min(Math.trunc(Number(product.maxQuantity ?? MAX_QUANTITY)) || 0, MAX_QUANTITY))
  const next = Math.max(0, Math.min(Math.trunc(Number(quantity)) || 0, max))
  if (next === 0) {
    if (carts[merchantId]) {
      delete carts[merchantId].items[product.id]
      if (!Object.keys(carts[merchantId].items).length) delete carts[merchantId]
    }
    persistCart()
    return { ok: true }
  }
  if (!carts[merchantId]) carts[merchantId] = { merchantId, merchantName: "", items: Object.create(null) }
  const cart = carts[merchantId]
  cart.merchantName = merchant?.name || cart.merchantName || ""
  cart.items[product.id] = {
    product: {
      id: product.id,
      merchant_id: product.merchant_id,
      name: product.name,
      description: product.description || "",
      category: product.category || "",
      image_url: product.image_url || "",
      price_cents: product.price_cents,
      maxQuantity: max,
    },
    quantity: next,
  }
  persistCart()
  return { ok: true }
}

export function clearCart(merchantId) {
  loadCart()
  delete carts[merchantId]
  persistCart()
}

function persistCart() {
  uni.setStorageSync(CART_KEY, {
    version: 2,
    carts,
  })
}
