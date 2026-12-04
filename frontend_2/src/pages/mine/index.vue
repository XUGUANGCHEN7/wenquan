<script setup>
import { ref } from "vue"
import { onShow, onHide } from "@dcloudio/uni-app"
import config from "../../config"
import EntryGrid from "../../components/entry-grid.vue"
import { getToken, saveSession, resumeAfterLogin, safeMemberTarget } from "../../utils/session.js"
import { request, loginMemberPreview, showError } from "../../utils/api"
import { formatMoney } from "../../utils/money"

const loggedIn = ref(false)
const profile = ref(null)
const balance = ref(null)
const loading = ref(false)
const profileError = ref("")
const balanceError = ref("")
const loginBusy = ref(false)
const loginError = ref("")
const registrationToken = ref("")
const nickname = ref("")
const consent = ref(false)
const memberCenter = "/pages/mine/index"
let returnTo = memberCenter
let generation = 0
let pageVisible = false
const orderEntries = [
  { key: "DINING", label: "点餐订单", icon: "file" },
  { key: "RECHARGE", label: "储值记录", icon: "plus-circle" },
  { key: "REFUND", label: "退款记录", icon: "rotate-left" },
]
const serviceEntries = [
  { key: "profile", label: "个人信息", icon: "user" },
  { key: "security", label: "账户安全", icon: "lock" },
  { key: "contact", label: "联系客服", icon: "phone" },
  { key: "notice", label: "预约须知", icon: "question-circle" },
  { key: "about", label: "关于我们", icon: "info-circle" },
]
onShow(() => {
  pageVisible = true
  const target = uni.getStorageSync("dining_member_return")
  if (target) {
    returnTo = safeMemberTarget(target)
    uni.removeStorageSync("dining_member_return")
  }
  return loadProfile()
})
onHide(() => {
  pageVisible = false
  generation++
})
async function loadProfile() {
  const version = ++generation
  const token = getToken()
  loggedIn.value = !!token
  profile.value = null
  balance.value = null
  profileError.value = ""
  balanceError.value = ""
  loading.value = false
  if (!token) return
  loading.value = true
  const results = await Promise.allSettled([request("/members/me"), request("/wallet/balance")])
  if (version !== generation) return
  if (token !== getToken()) { loggedIn.value = false; loading.value = false; return }
  const [member, wallet] = results
  if (member.status === "fulfilled") profile.value = member.value
  else profileError.value = member.reason.message || "会员信息加载失败"
  if (wallet.status === "fulfilled" && Number.isInteger(wallet.value.available_cents)) balance.value = formatMoney(wallet.value.available_cents)
  else balanceError.value = wallet.status === "rejected" ? wallet.reason.message : "余额读取失败，请重试"
  loading.value = false
}
function scrollToLoginCard() {
  if (pageVisible) uni.pageScrollTo?.({ selector: ".member-login-card", duration: 0 })
}
function cancelRegistration() {
  registrationToken.value = ""
  consent.value = false
  nickname.value = ""
  loginError.value = ""
  returnTo = memberCenter
}
async function completeLogin(result) {
  saveSession(result)
  const target = returnTo
  cancelRegistration()
  if (!pageVisible) return
  if (target.split("?")[0] === memberCenter) await loadProfile()
  else resumeAfterLogin(target)
}
async function goLogin(target = returnTo) {
  if (loginBusy.value) return
  returnTo = safeMemberTarget(target)
  if (registrationToken.value) {
    scrollToLoginCard()
    return
  }
  loginBusy.value = true
  loginError.value = ""
  try {
    const result = await new Promise((resolve, reject) => uni.login({ provider: "weixin", success: resolve, fail: reject }))
    if (!result.code) throw new Error("未取得微信登录凭证，请重试")
    const login = await request("/auth/wechat/login?client=dining", { method: "POST", auth: false, data: { code: result.code } })
    if (login.status === "AUTHENTICATED") await completeLogin(login)
    else if (login.status === "REGISTER_REQUIRED") {
      registrationToken.value = login.registration_token
      scrollToLoginCard()
    } else throw new Error("登录状态异常，请重新登录")
  } catch (error) {
    loginError.value = error?.message || error?.errMsg || "微信登录失败，请重新尝试"
    scrollToLoginCard()
  } finally { loginBusy.value = false }
}
async function register(event) {
  if (loginBusy.value || !consent.value || !registrationToken.value) return
  const detail = event.detail
  const phoneCode = detail?.code
  if (!phoneCode) {
    const message = typeof detail?.errMsg === "string" ? detail.errMsg.trim() : ""
    if (/\buser (?:deny|cancel)\b/i.test(message)) {
      loginError.value = "你已取消手机号授权，可再次点击授权"
      return
    }
    loginError.value = "微信未返回手机号授权凭证，请重试"
    if (config.memberDevPreview) {
      const diagnostics = [
        Number.isInteger(detail?.errno) ? "errno " + detail.errno : "",
        message.slice(0, 120),
      ].filter(Boolean)
      if (diagnostics.length) loginError.value += "（" + diagnostics.join("，") + "）"
    }
    return
  }
  loginBusy.value = true
  loginError.value = ""
  try {
    const result = await request("/auth/wechat/register?client=dining", {
      method: "POST",
      auth: false,
      data: {
        registration_token: registrationToken.value, phone_code: phoneCode,
        nickname: nickname.value.trim(), consent: true, link_existing: true,
      },
    })
    await completeLogin(result)
  } catch (error) {
    loginError.value = error.message || "注册未完成，请重新微信登录后再授权"
    registrationToken.value = ""
    consent.value = false
  } finally { loginBusy.value = false }
}
const updateNickname = event => { nickname.value = event.detail.value }
function showAgreement() {
  uni.navigateTo({ url: "/pages/account-info/index?document=agreement" })
}
function showPhoneInfo() {
  uni.navigateTo({ url: "/pages/account-info/index" })
}
function showPrivacy() {
  if (typeof wx !== "undefined" && typeof wx.openPrivacyContract === "function") {
    wx.openPrivacyContract({ fail: showPhoneInfo })
    return
  }
  showPhoneInfo()
}
function goOrders(filter = "ALL") {
  if (filter === "DINING") return goDiningOrders()
  uni.setStorageSync("member_order_filter", filter)
  if (!getToken()) { return goLogin("/pages/member-orders/index") }
  uni.navigateTo({ url: "/pages/member-orders/index" })
}
function goWallet(entries = false) {
  const url = entries ? "/pages/wallet/transactions" : "/pages/wallet/index"
  if (!getToken()) { return goLogin(url) }
  uni.navigateTo({ url })
}
function goService(key) {
  const url = "/pages/member-service/index?section=" + key
  if (["profile", "security"].includes(key) && !getToken()) { return goLogin(url) }
  uni.navigateTo({ url })
}
async function devLogin() {
  if (!config.memberDevPreview || loginBusy.value) return
  loginBusy.value = true
  loginError.value = ""
  try {
    await completeLogin(await loginMemberPreview())
  } catch (error) {
    loginError.value = error.message || "开发预览登录失败"
    showError(error)
  } finally { loginBusy.value = false }
}
function goDiningOrders() {
  uni.setStorageSync("dining_order_filter", "ALL")
  uni.switchTab({ url: "/pages/orders/index" })
}
</script>
<template>
  <view class="page mine-page">
    <view class="member-header">
      <image class="member-header-bg" src="/static/mine/member-header.jpg" mode="aspectFill" />
      <view class="member-header-shade" />
      <text class="member-brand">♨ 蜀道温泉点餐</text>
      <view class="member-profile" :class="{ 'guest-profile': !loggedIn }" @tap="loggedIn ? goService('profile') : goLogin()">
        <image class="member-avatar" :src="profile?.avatar_url || '/static/mine/default-avatar.png'" mode="aspectFill" />
        <view class="member-profile-copy">
          <view class="member-name-row">
            <text class="member-name">{{ loggedIn ? loading ? '正在读取会员信息…' : profile?.nickname || '会员' : '登录 / 注册' }}</text>
            <text v-if="loggedIn" class="member-badge">会员</text>
            <wd-icon v-else name="arrow-right" size="24rpx" color="#fff" aria-hidden="true" />
          </view>
          <text class="member-welcome">{{ loggedIn ? '欢迎回来，畅享蜀道温泉点餐服务' : '登录后享受蜀南温泉会员服务' }}</text>
        </view>
        <text v-if="loggedIn" class="profile-arrow">›</text>
      </view>
    </view>
    <view class="mine-content">
      <view v-if="loggedIn" class="member-balance-card">
        <image class="balance-background" src="/static/mine/member-balance.jpg" mode="aspectFill" />
        <view class="balance-content">
          <view class="balance-heading"><text>会员余额</text><button class="balance-details" @tap="goWallet(true)">余额明细 ›</button></view>
          <text class="balance-amount"><text>¥</text>{{ loading ? '加载中…' : balance ?? '—' }}</text>
          <text class="balance-description">可用于门票、私汤预约和点餐</text>
          <text v-if="balanceError || profileError" class="member-error">{{ balanceError || profileError }}</text>
          <button v-if="balanceError || profileError" class="retry-link" @tap="loadProfile">重新加载</button>
          <view class="balance-actions"><button class="voucher-button" @tap="goOrders('VOUCHERS')">我的卡券</button><button class="recharge-button" @tap="goWallet(false)">立即储值</button></view>
        </view>
      </view>
      <view v-else class="member-login-card">
        <view v-if="registrationToken" class="member-registration">
          <text class="registration-title">验证手机号</text>
          <text class="registration-hint">首次登录需授权手机号。如已在购票小程序注册，验证同一手机号可关联原会员账户。</text>
          <input
            class="registration-nickname"
            type="nickname"
            :value="nickname"
            maxlength="80"
            placeholder="昵称（选填）"
            @input="updateNickname"
            @blur="updateNickname"
          />
          <checkbox-group class="registration-consent" @change="consent = $event.detail.value.includes('agree')">
            <label><checkbox value="agree" :checked="consent" color="#246B61" />我同意验证手机号并关联本人已有会员账户</label>
          </checkbox-group>
          <text class="login-terms-link registration-link" @tap="showPhoneInfo">《手机号使用说明》</text>
          <button v-if="consent" class="wechat-login-button registration-submit" open-type="getPhoneNumber" :loading="loginBusy" :disabled="loginBusy" @getphonenumber="register">授权手机号并登录</button>
          <button v-else class="wechat-login-button registration-submit" disabled>授权手机号并登录</button>
          <button class="registration-cancel" :disabled="loginBusy" @tap="cancelRegistration">暂不注册</button>
        </view>
        <template v-else>
          <button class="wechat-login-button" :loading="loginBusy" :disabled="loginBusy" @tap="goLogin()">
            <view class="wechat-login-icon" aria-hidden="true">
              <view class="wechat-login-bubble bubble-back" />
              <view class="wechat-login-bubble bubble-front" />
            </view>
            <text>{{ loginBusy ? '正在登录…' : '微信快捷登录' }}</text>
          </button>
          <template v-if="config.memberDevPreview">
            <button class="dev-login-button" :disabled="loginBusy" @tap="devLogin">开发预览：直接进入</button>
            <text class="dev-hint">仅开发环境使用</text>
          </template>
          <view class="login-terms">
            <text>登录前请阅读</text><text class="login-terms-link" @tap="showAgreement">《用户协议》</text><text>与</text><text class="login-terms-link" @tap="showPrivacy">《隐私政策》</text>
          </view>
        </template>
        <text v-if="loginError" class="member-error">{{ loginError }}</text>
      </view>
      <view class="member-white-card">
        <view class="member-card-head"><text>我的订单</text></view>
        <entry-grid :items="orderEntries" :columns="3" @select="goOrders" />
      </view>
      <view class="member-white-card">
        <view class="member-card-head"><text>常用服务</text></view>
        <entry-grid :items="serviceEntries" :columns="5" @select="goService" />
      </view>
    </view>
  </view>
</template>
<style>
@import "./style.css";
</style>
