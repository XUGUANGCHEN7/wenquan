import test from "node:test"
import assert from "node:assert/strict"

test("development builds show member preview in DevTools without account info", async () => {
  const previousMode = process.env.NODE_ENV
  const previousUni = globalThis.uni
  const cases = [
    { mode: "development", platform: "devtools", version: undefined, enabled: true },
    { mode: "development", platform: "devtools", version: "unavailable", enabled: true },
    { mode: "development", platform: "devtools", version: "trial", enabled: false },
    { mode: "development", platform: "devtools", version: "release", enabled: false },
    { mode: "development", platform: "android", version: undefined, enabled: false },
    { mode: "development", platform: "android", version: "develop", enabled: true },
    { mode: "production", platform: "devtools", version: undefined, enabled: false },
    { mode: "production", platform: "android", version: "develop", enabled: false },
  ]
  try {
    for (const [index, { mode, platform, version, enabled }] of cases.entries()) {
      process.env.NODE_ENV = mode
      globalThis.uni = {
        getDeviceInfo: () => ({ platform }),
        getAccountInfoSync() {
          if (version === "unavailable") throw new Error("Account info unavailable")
          return { miniProgram: { envVersion: version } }
        },
      }
      const configUrl = new URL(`../src/config.js?preview=${index}`, import.meta.url)
      const { default: config } = await import(configUrl.href)
      assert.equal(config.memberDevPreview, enabled, `${mode} / ${platform} / ${version}`)
    }
  } finally {
    if (previousMode === undefined) delete process.env.NODE_ENV
    else process.env.NODE_ENV = previousMode
    if (previousUni === undefined) delete globalThis.uni
    else globalThis.uni = previousUni
  }
})

test("demo member login is disabled outside the developer preview", async () => {
  const { default: config } = await import("../src/config.js")
  const { loginMemberPreview } = await import("../src/utils/api.js")
  const previous = config.memberDevPreview
  config.memberDevPreview = false
  let requests = 0
  globalThis.uni = { request: () => { requests++ } }
  try {
    await assert.rejects(loginMemberPreview(), error => error.code === "AUTH_REQUIRED")
    assert.equal(requests, 0)
  } finally {
    config.memberDevPreview = previous
    delete globalThis.uni
  }
})

test("developer preview uses the existing unauthenticated demo endpoint", async () => {
  const { default: config } = await import("../src/config.js")
  const { loginMemberPreview } = await import("../src/utils/api.js")
  const requests = []
  const previous = config.memberDevPreview
  config.memberDevPreview = true
  globalThis.uni = {
    request(options) {
      requests.push(options)
      options.success({ statusCode: 200, data: { access_token: "preview-token" } })
    },
  }
  try {
    assert.deepEqual(await loginMemberPreview(), { access_token: "preview-token" })
    assert.equal(requests.length, 1)
    assert.match(requests[0].url, /\/auth\/dev$/)
    assert.equal(requests[0].method, "POST")
    assert.deepEqual(requests[0].data, { role: "member" })
    assert.equal(requests[0].header.Authorization, undefined)
  } finally {
    config.memberDevPreview = previous
    delete globalThis.uni
  }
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
