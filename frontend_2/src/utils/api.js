import config from "../config.js"
import { clearSession, getToken } from "./session.js"

export function request(path, { method = "GET", data, auth = true } = {}) {
  const token = auth ? getToken() : ""
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${config.apiBase}${path}`,
      method,
      data,
      timeout: 12000,
      header: {
        "Content-Type": "application/json",
        ...(auth && token ? { Authorization: `Bearer ${token}` } : {}),
      },
      success(response) {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data)
          return
        }
        const body = response.data || {}
        if (auth && token && token === getToken() && (response.statusCode === 401 || body.code === "MEMBER_DISABLED")) {
          clearSession()
        }
        const error = new Error(body.message || `请求失败（${response.statusCode}）`)
        error.code = body.code || (response.statusCode === 401 ? "AUTH_INVALID" : "HTTP_ERROR")
        reject(error)
      },
      fail(error) {
        reject(new Error(error.errMsg || "网络连接失败，请稍后重试"))
      },
    })
  })
}

export async function loginMemberPreview() {
  if (!config.memberDevPreview) {
    const error = new Error("开发预览未开启，请使用微信登录")
    error.code = "AUTH_REQUIRED"
    throw error
  }
  return request("/auth/dev", { method: "POST", data: { role: "member" }, auth: false })
}

export async function payOrder(orderNo, method) {
  const payment = await request(`/orders/${orderNo}/payments`, {
    method: "POST",
    data: { method: method.toLowerCase() },
  })
  if (method === "WECHAT") {
    if (!config.development) throw new Error("正式微信支付适配器尚未配置")
    await request(`/payments/${payment.payment_no}/mock-confirm`, { method: "POST" })
  }
  return request(`/dining/orders/${orderNo}`)
}

export function showError(error) {
  if (error.code === 'AUTH_REQUIRED') return
  uni.showToast({ title: (error.message || "操作失败").slice(0, 40), icon: "none", duration: 3000 })
}
