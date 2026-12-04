import config from "../config.js"
import { clearSession, getToken, saveSession, safeMemberTarget } from "./session.js"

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

export async function loginMember() {
  if (!config.development) {
    const target = uni.getStorageSync('dining_member_return') || '/pages/mine/index'
    uni.navigateTo({ url: '/pages/login/index?returnTo=' + encodeURIComponent(safeMemberTarget(target)) })
    const error = new Error('请完成微信登录和手机号授权')
    error.code = 'AUTH_REQUIRED'
    throw error
  }
  const result = await request("/auth/dev", { method: "POST", data: { role: "member" }, auth: false })
  saveSession(result)
  return result
}

function sleep(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds))
}

export async function payWechatPayment(paymentNo) {
  const prepay = await request(`/payments/${paymentNo}/wechat/prepay`, { method: "POST" })
  if (prepay.mode === "mock") {
    await request(`/payments/${paymentNo}/mock-confirm`, { method: "POST" })
    return { mode: "mock" }
  }
  if (prepay.mode === "paid") return { mode: "paid" }
  try {
    await new Promise((resolve, reject) => {
      uni.requestPayment({
        provider: "wxpay",
        timeStamp: prepay.timeStamp,
        nonceStr: prepay.nonceStr,
        package: prepay.package,
        signType: prepay.signType,
        paySign: prepay.paySign,
        success: resolve,
        fail: reject,
      })
    })
  } catch (error) {
    const detail = error && error.errMsg ? error.errMsg : ""
    const failure = new Error(detail.includes("cancel") ? "已取消支付" : "微信支付未完成")
    failure.code = detail.includes("cancel") ? "PAY_CANCELLED" : "PAY_FAILED"
    throw failure
  }
  return { mode: "wechat" }
}

async function waitForDiningOrder(orderNo, attempts = 6) {
  for (let index = 0; index < attempts; index += 1) {
    const order = await request(`/dining/orders/${orderNo}`)
    if (order.status !== "PENDING") return order
    await sleep(700)
  }
  return request(`/dining/orders/${orderNo}`)
}

export async function payOrder(orderNo, method) {
  if (method === "WECHAT" && !getToken()) await loginMember()
  const payment = await request(`/orders/${orderNo}/payments`, {
    method: "POST",
    data: { method: method.toLowerCase() },
  })
  if (method === "WECHAT") {
    const channel = await payWechatPayment(payment.payment_no)
    if (channel.mode === "mock" || channel.mode === "paid") return request(`/dining/orders/${orderNo}`)
    return waitForDiningOrder(orderNo)
  }
  return request(`/dining/orders/${orderNo}`)
}

export function showError(error) {
  if (error.code === 'AUTH_REQUIRED') return
  uni.showToast({ title: (error.message || "操作失败").slice(0, 40), icon: "none", duration: 3000 })
}
