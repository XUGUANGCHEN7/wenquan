import config from "../config.js"
import { getToken, clearSession, redirectToLogin } from "./session.js"

export function request(path, { method = "GET", data, auth = true } = {}) {
  const token = auth ? getToken() : ""
  if (auth && !token) {
    redirectToLogin()
    const error = new Error("请先登录并完成手机号注册")
    error.code = "AUTH_REQUIRED"
    return Promise.reject(error)
  }
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${config.apiBase}${path}`,
      method,
      data,
      timeout: 10000,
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
        if (auth && token === getToken() && (response.statusCode === 401 || body.code === "MEMBER_DISABLED")) {
          clearSession()
          redirectToLogin()
        }
        const error = new Error(body.message || `请求失败（${response.statusCode}）`)
        error.code = body.code || "HTTP_ERROR"
        reject(error)
      },
      fail(error) {
        reject(new Error(error.errMsg || "网络连接失败，请稍后重试"))
      },
    })
  })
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

async function waitForOrder(orderNo, attempts = 6) {
  for (let index = 0; index < attempts; index += 1) {
    const order = await request(`/orders/${orderNo}`)
    if (order.status !== "PENDING") return order
    await sleep(700)
  }
  return request(`/orders/${orderNo}`)
}

export async function payOrder(orderNo, method) {
  const payment = await request(`/orders/${orderNo}/payments`, {
    method: "POST",
    data: { method: method.toLowerCase() },
  })
  if (method === "WECHAT") {
    const channel = await payWechatPayment(payment.payment_no)
    if (channel.mode === "mock" || channel.mode === "paid") return request(`/orders/${orderNo}`)
    return waitForOrder(orderNo)
  }
  return request(`/orders/${orderNo}`)
}

export function showError(error) {
  if (["AUTH_REQUIRED", "AUTH_INVALID", "REGISTRATION_REQUIRED", "MEMBER_DISABLED"].includes(error.code)) return
  uni.showToast({ title: (error.message || "操作失败").slice(0, 40), icon: "none", duration: 3000 })
}
