const fs = require("node:fs")
const path = require("node:path")
const vm = require("node:vm")
const assert = require("node:assert/strict")
const root = path.resolve(process.argv[2] || "dist/dev/mp-weixin")
function walk(dir) { return fs.readdirSync(dir, {withFileTypes:true}).flatMap(entry => entry.isDirectory() ? walk(path.join(dir,entry.name)) : [path.join(dir,entry.name)]) }
const files = walk(root).filter(file => file.endsWith(".js"))
let count = 0
for (const file of files) {
  const code = fs.readFileSync(file,"utf8")
  for (const match of code.matchAll(/require\(["'](\.[^"']+)["']\)/g)) {
    const target = path.resolve(path.dirname(file),match[1])
    assert.ok(fs.existsSync(target) || fs.existsSync(target+".js") || fs.existsSync(path.join(target,"index.js")), `Missing dependency ${path.relative(root,file)} -> ${match[1]}`)
    count++
  }
}
for (const page of ["room", "merchant", "checkout"]) {
  const entry = fs.readFileSync(path.join(root,"pages",page,"index.js"),"utf8")
  assert.ok(!/require\(["'][^"']*utils\/(?:cart|cart-store|dining-cart-state)\.js["']\)/.test(entry), `${page} must not require a standalone cart module`)
}
// Execute the real bundled Vue runtime and cart, with only native wx APIs mocked.
const saved = new Map()
const info = {platform:"devtools",language:"zh_CN",SDKVersion:"3.18.0",version:"8.0",brand:"devtools",model:"test",system:"Windows",pixelRatio:2,windowWidth:375,windowHeight:812,screenWidth:375,screenHeight:812,safeArea:{top:0,left:0,right:375,bottom:812,width:375,height:812}}
const wx = new Proxy({getSystemInfoSync:()=>info,getDeviceInfo:()=>info,getWindowInfo:()=>info,getAppBaseInfo:()=>info,getStorageSync:key=>saved.get(key),setStorageSync:(key,value)=>saved.set(key,value),canIUse:()=>true},{get:(target,key)=>key in target?target[key]:(()=>{})})
const moduleUnderTest = {exports:{}}
const context = {module:moduleUnderTest,exports:moduleUnderTest.exports,wx,console,setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,clearInterval(){},getApp:()=>({globalData:{}}),getCurrentPages:()=>[],Behavior:value=>value,App(){},Page(){},Component(){},__wxConfig:{},__wxAppCode__:{},Promise,Map,Set}
context.global = context
context.globalThis = context
vm.runInNewContext(fs.readFileSync(path.join(root,"common/vendor.js"),"utf8"),context,{timeout:10000})
const cart = moduleUnderTest.exports
const a = cart.useMerchantCart("A")
const b = cart.useMerchantCart("B")
cart.setItemQuantity({id:"rice",merchant_id:"A",price_cents:3800},{name:"A"},2)
cart.setItemQuantity({id:"tea",merchant_id:"A",price_cents:1600},{name:"A"},1)
cart.setItemQuantity({id:"rice",merchant_id:"B",price_cents:1200},{name:"B"},3)
assert.equal(a.cartTotalCents.value,9200)
assert.equal(a.cartCount.value,3)
assert.equal(b.cartTotalCents.value,3600)
cart.clearCart("A")
assert.equal(a.cartTotalCents.value,0)
assert.equal(b.cartCount.value,3)
console.log(`PASS ${count} compiled dependencies; actual common/vendor carts keep A/B independent without standalone cart imports`)
