<script setup>
import { ref } from "vue"
import { onShow, onHide } from "@dcloudio/uni-app"
import config from "../../config"
import EntryGrid from "../../components/entry-grid.vue"
import { getToken, resumeAfterLogin } from "../../utils/session.js"
import { request, loginMember, showError } from "../../utils/api"
import { formatMoney } from "../../utils/money"

const loggedIn = ref(false)
const profile = ref(null)
const balance = ref(null)
const loading = ref(false)
const profileError = ref("")
const balanceError = ref("")
const devBusy = ref(false)
const loginError = ref("")
let generation = 0
const orderEntries = [
  { key: "DINING", label: "点餐订单", icon: "ordered-list" },
  { key: "RECHARGE", label: "储值记录", icon: "history" },
  { key: "REFUND", label: "退款记录", icon: "history" },
]
const serviceEntries = [
  { key: "profile", label: "个人信息", icon: "user" },
  { key: "security", label: "账户安全", icon: "lock" },
  { key: "contact", label: "联系客服", icon: "phone" },
  { key: "notice", label: "预约须知", icon: "question-circle" },
  { key: "about", label: "关于我们", icon: "info-circle" },
]
onShow(loadProfile)
onHide(() => { generation++ })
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
async function goLogin(target = "/pages/mine/index") {
  if (devBusy.value) return
  devBusy.value = true
  loginError.value = ""
  try {
    if (!uni.getStorageSync("dining_member_return")) uni.setStorageSync("dining_member_return", target)
    await loginMember()
    const destination = uni.getStorageSync("dining_member_return") || target
    uni.removeStorageSync("dining_member_return")
    await loadProfile()
    if (destination !== "/pages/mine/index") resumeAfterLogin(destination)
  } catch (reason) { if (reason.code !== 'AUTH_REQUIRED') { loginError.value = reason.message || "会员登录失败"; showError(reason) } }
  finally { devBusy.value = false }
}
function copyMemberNo() {
  if (!loggedIn.value || !profile.value?.member_no) return
  uni.setClipboardData({ data: String(profile.value.member_no) })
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
function devLogin() { return goLogin() }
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
      <view class="member-profile" @tap="loggedIn ? goService('profile') : goLogin()">
        <image class="member-avatar" :src="profile?.avatar_url || '/static/mine/default-avatar.png'" mode="aspectFill" />
        <view class="member-profile-copy">
          <view class="member-name-row"><text class="member-name">{{ loggedIn ? loading ? '正在读取会员信息…' : profile?.nickname || '会员' : '欢迎来到蜀道温泉点餐' }}</text><text v-if="loggedIn" class="member-badge">会员</text></view>
          <view v-if="loggedIn && profile?.member_no" class="member-number" @tap.stop="copyMemberNo"><text>会员号：{{ profile.member_no }}</text><text>复制</text></view>
          <text class="member-welcome">{{ loggedIn ? '欢迎回来，畅享蜀道温泉点餐服务' : '登录后享受会员服务' }}</text>
        </view>
        <text class="profile-arrow">›</text>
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
        <text class="login-title">开启你的温泉会员之旅</text><text class="login-description">登录后查看会员余额、订单与票券；未登录也可扫码点餐</text>
        <button class="recharge-button" :loading="devBusy" :disabled="devBusy" @tap="goLogin()">{{ config.development ? "开发预览：绑定演示会员" : "会员登录与绑定" }}</button>
        <text v-if="config.development" class="dev-hint">仅用于开发预览，绑定演示会员；未登录也可扫码点餐</text>
        <text v-if="loginError" class="member-error">{{ loginError }}</text>
      </view>
      <view class="member-white-card">
        <view class="member-card-head"><text>我的订单</text><button @tap="goOrders('ALL')">全部订单 ›</button></view>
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
