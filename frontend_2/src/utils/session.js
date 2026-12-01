const TOKEN_KEY = "dining_member_token"

export function getToken() {
  return uni.getStorageSync(TOKEN_KEY) || ""
}

export function saveSession(result) {
  const token = result?.access_token
  if (!token) throw new Error("登录响应缺少访问令牌")
  uni.setStorageSync(TOKEN_KEY, token)
  return token
}

export function clearSession() {
  uni.removeStorageSync(TOKEN_KEY)
}
const memberPages = new Set(["/pages/mine/index", "/pages/member-orders/index", "/pages/member-orders/detail", "/pages/wallet/index", "/pages/wallet/transactions", "/pages/member-service/index", "/pages/account-info/index"])
export function safeMemberTarget(target) {
  return typeof target === "string" && target.length <= 1600 && memberPages.has(target.split("?")[0]) ? target : "/pages/mine/index"
}
export function redirectToLogin(target = "/pages/mine/index") {
  uni.setStorageSync("dining_member_return", safeMemberTarget(target))
  uni.switchTab({ url: "/pages/mine/index" })
}
export function resumeAfterLogin(target) {
  const url = safeMemberTarget(target)
  if (url === "/pages/mine/index") uni.switchTab({ url })
  else uni.navigateTo({ url })
}
