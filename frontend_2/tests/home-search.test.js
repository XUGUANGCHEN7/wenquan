import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { parse, compileScript } from "@vue/compiler-sfc"
import { transformSync } from "esbuild"
import * as vue from "vue"
import { merchantCover, merchantDescription, menuImage } from "../src/utils/presentation.js"
import { resolveMediaUrl } from "../src/utils/media.js"
import { parseRoomCode } from "../src/utils/room-code.js"

function home(request = async () => [], location = { scene: "PUBLIC_RESTAURANT" }) {
  const urls = []
  const hooks = {}
  globalThis.uni = { navigateTo: options => urls.push(options.url), showToast() {} }
  const { descriptor } = parse(fs.readFileSync(new URL("../src/pages/room/index.vue", import.meta.url), "utf8"))
  const code = transformSync(compileScript(descriptor, { id: "home" }).content, { format: "cjs", loader: "js" }).code
  const module = { exports: {} }
  new Function("require", "module", "exports", code)(name => {
    if (name === "vue") return vue
    if (name === "@dcloudio/uni-app") return { onLoad: fn => { hooks.load = fn }, onShow: fn => { hooks.show = fn } }
    if (name.endsWith("/api")) return { request, showError() {} }
    if (name.endsWith("/room-code")) return { parseRoomCode }
    if (name.endsWith("/presentation")) return { merchantCover, merchantDescription, menuImage }
    if (name.endsWith("/dining-store")) return {
      diningLocation: location,
      isPublicRestaurant: vue.computed(() => location.scene === "PUBLIC_RESTAURANT"),
      loadLocation() {},
      setPrivateRoom: room => Object.assign(location, { scene: "PRIVATE_ROOM", ...room }),
      refreshDiningLocation: async () => {
        if (location.scene === "PUBLIC_RESTAURANT" || location.canOrder) return true
        const context = await request(`/dining/room-context/${location.roomCode}`)
        if (context?.can_order !== true) return false
        Object.assign(location, { canOrder: true, roomNumber: context.room_number })
        return true
      },
    }
    if (name.endsWith("/dining-cart-state")) return { cartSummaries: vue.ref([]), totalCartCount: vue.ref(0), cartCountFor: () => 0, loadCart() {} }
    return {}
  }, module, module.exports)
  return { state: module.exports.default.setup({}, { expose() {} }), urls, hooks }
}

test("returning home reloads the storefront image saved by the admin", async () => {
  let imageUrl = "/media/uploads/old.jpg"
  const { state: s, hooks } = home(async url => url === "/dining/merchants"
    ? [{ id: "merchant-laoli", name: "老李家常菜", image_url: imageUrl }]
    : [])
  await s.loadHome()
  assert.equal(s.merchantCards.value[0].cover, resolveMediaUrl(imageUrl))
  imageUrl = "/media/uploads/new.jpg"
  await hooks.show()
  assert.equal(s.merchantCards.value[0].cover, resolveMediaUrl(imageUrl))
})
test("home shows all merchants without category state and keeps merchant/dish search and navigation", async () => {
  const { state: s, urls } = home()
  s.merchants.value = [{ id: "food", name: "山泉食坊" }, { id: "drinks", name: "青竹饮品" }]
  s.menuItems.value = [{ id: "rice", merchant_id: "food", name: "牛肉饭", description: "现做套餐" }, { id: "tea", merchant_id: "drinks", name: "清茶", description: "清凉饮品" }]
  assert.deepEqual(s.filteredMerchants.value.map(item => item.id), ["food", "drinks"])
  s.keyword.value = "山泉"
  assert.deepEqual(s.filteredMerchants.value.map(item => item.id), ["food"])
  s.keyword.value = "牛肉"
  assert.deepEqual(s.filteredMerchants.value.map(item => item.id), ["food"])
  assert.equal(s.matchedItems.value[0].id, "rice")
  s.keyword.value = "清凉"
  assert.deepEqual(s.filteredMerchants.value.map(item => item.id), ["drinks"])
  s.keyword.value = "不存在"
  assert.equal(s.filteredMerchants.value.length, 0)
  s.keyword.value = "  "
  assert.equal(s.filteredMerchants.value.length, 2)
  await s.goMerchant("merchant&A")
  assert.equal(urls[0], "/pages/merchant/index?merchant_id=merchant%26A")
})

test("home blocks merchant navigation when the selected private room cannot order", async () => {
  const location = { scene: "PRIVATE_ROOM", roomCode: "ROOM-01", canOrder: false }
  const { state, urls } = home(undefined, location)
  await state.goMerchant("shop")
  assert.deepEqual(urls, [])
  location.canOrder = true
  await state.goMerchant("shop")
  assert.deepEqual(urls, ["/pages/merchant/index?merchant_id=shop"])
})

test("a room QR replaces the saved pickup location and opens merchant ordering", async () => {
  const location = { scene: "PUBLIC_RESTAURANT" }
  const { state, urls, hooks } = home(async path => path === "/dining/room-context/ROOM-05"
    ? { room_number: "05", can_order: true }
    : [], location)
  await hooks.load({ scene: "ROOM-05" })
  assert.deepEqual(location, { scene: "PRIVATE_ROOM", roomCode: "ROOM-05", roomNumber: "05", canOrder: true })
  await state.goMerchant("shop")
  assert.deepEqual(urls, ["/pages/merchant/index?merchant_id=shop"])
})

test("location picker saves a room address even when ordering is unavailable", async () => {
  const rooms = [
    { room_code: "ROOM-01", room_number: "01", can_order: false },
    { room_code: "ROOM-02", room_number: "02", can_order: true },
  ]
  const selected = []
  globalThis.uni = { showToast() {} }
  const source = fs.readFileSync(new URL("../src/components/location-bar.vue", import.meta.url), "utf8")
  const { descriptor } = parse(source)
  const compiled = compileScript(descriptor, { id: "location" }).content
  const code = transformSync(compiled, { format: "cjs", loader: "js" }).code
  const module = { exports: {} }
  new Function("require", "module", "exports", code)(name => {
    if (name === "vue") return { ...vue, onMounted() {} }
    if (name.endsWith("/api")) return { request: async () => rooms }
    return {
      diningLocation: { scene: "PRIVATE_ROOM", roomCode: "ROOM-01" },
      requestRoomContext: async roomCode => ({
        room_number: roomCode.slice(-2),
        can_order: roomCode === "ROOM-02",
        message: roomCode === "ROOM-01" ? "此私汤房暂停送餐，请选择其他地点" : null,
      }),
      setPrivateRoom: room => selected.push(room),
      setPublicRestaurant: () => selected.push("PUBLIC"),
    }
  }, module, module.exports)
  const picker = module.exports.default.setup({}, { expose() {}, emit() {} })
  await picker.open()
  assert.deepEqual(picker.options.value.map(item => item.value), ["ROOM:ROOM-01", "ROOM:ROOM-02", "PUBLIC"])
  assert.match(picker.options.value[0].label, /暂不可下单/)
  assert.deepEqual(picker.pickerValue.value, ["ROOM:ROOM-01"])
  await picker.confirm({ value: "ROOM:ROOM-01" })
  await picker.confirm({ value: ["ROOM:ROOM-02"] })
  await picker.confirm({ value: "PUBLIC" })
  assert.deepEqual(selected, [
    { roomCode: "ROOM-01", roomNumber: "01", canOrder: false, message: "此私汤房暂停送餐，请选择其他地点" },
    { roomCode: "ROOM-02", roomNumber: "02", canOrder: true, message: null },
    "PUBLIC",
  ])
})
