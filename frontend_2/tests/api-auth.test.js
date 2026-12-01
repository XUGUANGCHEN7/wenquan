import test from "node:test"
import assert from "node:assert/strict"

test("production member login opens phone authorization instead of a demo identity", async () => {
  globalThis.uni = {getStorageSync:()=>'',getDeviceInfo:()=>({platform:'devtools'}),navigateTo:options=>{destination=options.url}}
  let destination=''
  const {default:config}=await import('../src/config.js')
  const previous=config.development;config.development=false
  try {
    const {loginMember}=await import('../src/utils/api.js')
    await assert.rejects(loginMember(), error=>error.code==='AUTH_REQUIRED')
    assert.match(destination,/^\/pages\/login\/index\?returnTo=/)
  } finally {config.development=previous;delete globalThis.uni}
})

test("a late 401 cannot clear a newer dining session", async () => {
  const store = new Map([["dining_member_token", "old-token"]])
  const callbacks = []
  globalThis.uni = {
    getDeviceInfo: () => ({ platform: "devtools" }),
    getStorageSync: (key) => store.get(key) || "",
    setStorageSync: (key, value) => store.set(key, value),
    removeStorageSync: (key) => store.delete(key),
    request: (options) => callbacks.push(options),
  }
  const { request } = await import("../src/utils/api.js")
  const pending = request("/wallet/balance")
  store.set("dining_member_token", "new-token")
  callbacks[0].success({ statusCode: 401, data: { message: "登录已失效" } })
  await assert.rejects(pending, (error) => error.code === "AUTH_INVALID")
  assert.equal(store.get("dining_member_token"), "new-token")
  delete globalThis.uni
})
