// Run the compiled merchant page against its WXML, not just source helpers.
const fs = require("node:fs")
const path = require("node:path")
const vm = require("node:vm")
const assert = require("node:assert/strict")
const root = path.resolve(process.argv[2] || "dist/dev/mp-weixin")
const templateRoot = path.resolve(process.argv[3] || root)
const cache = new Map()
const info = { platform: "devtools", language: "zh_CN", SDKVersion: "3.18.0", system: "Windows", safeArea: {} }
const wx = new Proxy({
  getSystemInfoSync: () => info, getDeviceInfo: () => info,
  getWindowInfo: () => info, getAppBaseInfo: () => info,
  getStorageSync: key => key === "dining_location" ? { scene: "PUBLIC_RESTAURANT" } : "",
  setStorageSync() {}, canIUse: () => true,
}, { get: (target, key) => target[key] || (() => {}) })
const context = vm.createContext({ wx, console, setTimeout, clearTimeout, setInterval, clearInterval,
  getApp: () => ({ globalData: {} }), getCurrentPages: () => [],
  Behavior: value => value, App() {}, Page() {}, Component() {}, __wxConfig: {}, __wxAppCode__: {} })
context.global = context
context.globalThis = context
function load(file) {
  file = path.resolve(file)
  if (cache.has(file)) return cache.get(file).exports
  const module = { exports: {} }
  cache.set(file, module)
  const run = vm.runInContext(`(function(require,module,exports){${fs.readFileSync(file, "utf8")}\n})`, context, { filename: file })
  run(name => load(path.resolve(path.dirname(file), name)), module, module.exports)
  return module.exports
}
async function main() {
  const vendor = load(path.join(root, "common/vendor.js"))
  const hooks = []
  const props = []
  // These three helpers require a mounted native page. Preserve the actual
  // compiled rendering, Vue reactivity, list mapping and presentation modules.
  vendor.onLoad = fn => hooks.push(fn)
  vendor.o = () => "event"
  vendor.p = value => { props.push(value); return `1,${props.length - 1},0` }
  let page
  context.wx.createPage = value => { page = value }
  let merchant = { id: "merchant-laoli", name: "老李家常菜", image_url: "/media/uploads/storefront.jpg" }
  let menu = Array.from({ length: 5 }, (_, i) => ({
    id: `dish-${i}`, merchant_id: merchant.id, name: `菜品${i}`,
    category: "家常菜", image_url: `/media/uploads/dish-${i}.jpg`,
    price_cents: 1200, stock: i === 4 ? 0 : 10, available: true,
  }))
  if (process.env.DINING_CHECK_LIVE === "1") {
    const merchantsResponse = await fetch("http://127.0.0.1:8000/api/v1/dining/merchants")
    assert.equal(merchantsResponse.status, 200)
    merchant = (await merchantsResponse.json()).find(item => item.id === merchant.id)
    assert.ok(merchant?.image_url, "uploaded storefront must be saved")
    const menuResponse = await fetch(`http://127.0.0.1:8000/api/v1/dining/menu?merchant_id=${merchant.id}`)
    assert.equal(menuResponse.status, 200)
    menu = await menuResponse.json()
    assert.ok(Array.isArray(menu) && menu.length > 0)
  }
  cache.set(path.join(root, "utils/api.js"), { exports: {
    request: async url => url === "/dining/merchants" ? [merchant] : menu,
    showError: error => { throw error },
  } })
  load(path.join(root, "pages/merchant/index.js"))
  const render = page.setup({})
  for (const hook of hooks) hook({ merchant_id: merchant.id })
  await new Promise(resolve => setImmediate(resolve))
  const wxml = fs.readFileSync(path.join(templateRoot, "pages/merchant/index.wxml"), "utf8")
  const heroKey = wxml.match(/class="merchant-cover" src="\{\{(\w+)\}\}"/)[1]
  const listKey = wxml.match(/wx:for="\{\{(\w+)\}\}" wx:for-item="item"/)[1]
  const imageKey = wxml.match(/class="product-image" src="\{\{item\.(\w+)\}\}"/)[1]
  const nameKey = wxml.match(/class="product-name">\{\{item\.(\w+)\}\}/)[1]
  const priceKey = wxml.match(/class="product-price">¥\{\{item\.(\w+)\}\}/)[1]
  const categoryKey = wxml.match(/wx:for="\{\{(\w+)\}\}" wx:for-item="category"/)[1]
  for (const quantity of [0, 1]) {
    vendor.clearCart(merchant.id)
    if (quantity) vendor.setItemQuantity(menu[0], merchant, quantity)
    const data = render({}, [])
    if (templateRoot !== root) console.log({ storefront: data[heroKey], listBinding: data[listKey], listType: typeof data[listKey], length: data[listKey]?.length })
    assert.ok(Array.isArray(data[listKey]), "WXML dish loop must receive the rendered dish array, not an event handler")
    assert.equal(typeof data[heroKey], "string", "storefront binding must be a URL string")
    assert.ok(data[heroKey].endsWith(merchant.image_url))
    assert.equal(data[listKey].length, menu.length)
    assert.ok(data[categoryKey].some(item => item.a === "人气推荐"))
    for (const [index, item] of data[listKey].entries()) {
      assert.equal(item[nameKey], menu[index].name)
      assert.equal(item[priceKey], (menu[index].price_cents / 100).toFixed(2))
      assert.equal(typeof item[imageKey], "string", "dish binding must be a URL string")
      assert.ok(!item[imageKey].includes("[object Object]"))
    }
    if (process.env.DINING_CHECK_LIVE === "1") {
      const imageResponse = await fetch(data[heroKey])
      assert.equal(imageResponse.status, 200, "uploaded storefront must be reachable")
      assert.match(imageResponse.headers.get("content-type"), /^image\//)
    }
    for (const binding of wxml.matchAll(/u-p="\{\{(\w+)(?:\.(\w+))?\}\}"/g)) {
      const values = binding[2] ? data[listKey].map(item => item[binding[2]]) : [data[binding[1]]]
      for (const value of values.filter(value => value !== undefined)) {
        assert.equal(typeof value, "string", `component props ${binding[0]} must be a cache pointer`)
        assert.match(value, /^\d+,\d+,\d+$/)
      }
    }
  }
  console.log(`PASS ${root}: compiled merchant JS/WXML agree for ${menu.length} dishes, images, component props and cart updates`)
}
main().catch(error => { console.error(error); process.exitCode = 1 })
