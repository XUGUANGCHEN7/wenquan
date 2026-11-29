import test from "node:test"
import assert from "node:assert/strict"
import { clearSession, getToken, saveSession } from "../src/utils/session.js"

function useStorage() {
  const store = new Map()
  globalThis.uni = {
    getStorageSync: (key) => store.get(key) || "",
    setStorageSync: (key, value) => store.set(key, value),
    removeStorageSync: (key) => store.delete(key),
  }
  return store
}

test("dining session stays independent and can be cleared", () => {
  const store = useStorage()
  saveSession({ access_token: "dining-token" })
  assert.equal(getToken(), "dining-token")
  assert.equal(store.has("member_token"), false)
  clearSession()
  assert.equal(getToken(), "")
  delete globalThis.uni
})

test("a session response without a token is rejected", () => {
  useStorage()
  assert.throws(() => saveSession({}), /缺少访问令牌/)
  delete globalThis.uni
})