<script setup>
import { ref } from "vue"
import { onLoad } from "@dcloudio/uni-app"
import { request, showError } from "../../utils/api"
import { getToken, clearSession, redirectToLogin } from "../../utils/session.js"

const section = ref("about")
const profile = ref(null)
const contactText = ref("")
const loading = ref(false)
const error = ref("")
const loggingOut = ref(false)
const titles = { identity: "身份与位置说明", profile: "个人信息", security: "账户安全", contact: "联系客服", notice: "预约须知", about: "关于我们" }
onLoad(async options => {
  section.value = Object.prototype.hasOwnProperty.call(titles, options.section) ? options.section : "about"
  uni.setNavigationBarTitle({ title: titles[section.value] })
  if (section.value === "contact") {
    loading.value = true
    try {
      const data = await request("/catalog/contact", { auth: false })
      contactText.value = typeof data?.text === "string" ? data.text.trim() : ""
    } catch {
      contactText.value = ""
    } finally {
      loading.value = false
    }
  }
  if (["profile", "security"].includes(section.value)) {
    if (!getToken()) { redirectToLogin(`/pages/member-service/index?section=${section.value}`); return }
    await loadProfile()
  }
})
async function loadProfile() {
  loading.value = true
  error.value = ""
  try { profile.value = await request("/members/me") }
  catch (reason) { error.value = reason.message || "会员信息读取失败"; showError(reason) }
  finally { loading.value = false }
}
function uniIdentity() { uni.navigateTo({ url: "/pages/member-service/index?section=identity" }) }
function phoneInfo() { uni.navigateTo({ url: "/pages/account-info/index" }) }
async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    const confirmed = await new Promise(resolve => uni.showModal({ title: "确认退出登录？", content: "退出后，订单和会员余额仍会保留在原账户中。", confirmText: "退出登录", success: result => resolve(result.confirm), fail: () => resolve(false) }))
    if (!confirmed) return
    await request("/auth/logout", { method: "POST" })
    clearSession()
    uni.showToast({ title: "已退出登录", icon: "none" })
    uni.switchTab({ url: "/pages/mine/index" })
  } catch (reason) { showError(reason) }
  finally { loggingOut.value = false }
}
</script>
<template>
  <view class="member-service-page">
    <view class="service-panel">
      <text class="service-title">{{ titles[section] }}</text>
      <text v-if="loading" class="service-copy">正在加载…</text>
      <view v-else-if="error"><text class="service-error">{{ error }}</text><button @tap="loadProfile">重新加载</button></view>
      <template v-else-if="section === 'profile'">
        <view class="info-row"><text>会员号</text><text>{{ profile?.member_no || '暂未获取' }}</text></view>
        <view class="info-row"><text>昵称</text><text>{{ profile?.nickname || '未设置' }}</text></view>
        <view class="info-row"><text>手机号</text><text>{{ profile?.phone_masked || '未提供' }}</text></view>
        <button
          class="profile-logout-button"
          hover-class="profile-logout-pressed"
          :hover-start-time="0"
          :hover-stay-time="120"
          :disabled="loggingOut"
          :loading="loggingOut"
          @tap="logout"
        >退出登录</button>
      </template>
      <template v-else-if="section === 'security'">
        <view class="info-row"><text>当前手机号</text><text>{{ profile?.phone_masked || '未提供' }}</text></view>
        <text class="service-copy">使用微信登录，无需设置密码。退出登录会撤销当前会话，不会清空余额或删除订单。</text>
        <button class="light-button" @tap="phoneInfo">查看个人信息使用说明</button>
        <button class="light-button" @tap="uniIdentity">身份与位置说明</button>
        <button class="logout-button" :disabled="loggingOut" :loading="loggingOut" @tap="logout">退出登录</button>
      </template>
      <template v-else-if="section === 'identity'">
        <text class="service-copy">私汤房号或公共餐厅桌码只定位履约位置，不证明访客身份，也不授予会员余额扣款权限。</text>
        <text class="service-copy">两个小程序的 OpenID 不同，正式环境需通过安全授权绑定到同一个 member_id，不会静默合并或重复开卡。</text>
      </template>
      <template v-else-if="section === 'notice'">
        <text class="service-copy">点餐价格、库存及支付结果以服务端确认为准。私汤按所选房号送餐，公共餐厅点餐到店取餐。</text>
        <text class="service-copy">私汤预约时不选择具体房号，到店后由前台分房，实际使用从前台分房起算。</text>
        <text class="service-copy">连续场次需相邻，作为一个订单预约。房间库存、价格和时间以预约页面及服务端最终确认为准。</text>
        <text class="service-copy">待支付预约预占保留15分钟。晚到冲突、取消与退款按现有业务规则由前台协助处理。</text>
        <text class="service-copy">公共浴池门票付款后30天内有效，须符合工作日票或节假日票适用日期；节假日包含周六、周日及后台配置节假日。请在订单详情查看票券及核验二维码。</text>
      </template>
      <template v-else-if="section === 'contact'">
        <text v-if="contactText" class="service-copy contact-text" user-select>{{ contactText }}</text>
        <template v-else>
          <text class="service-copy">请联系蜀道温泉园区前台，或拨打园区现场公示的服务电话。</text>
          <text class="service-copy">咨询订单、核销或退款时，可在订单详情复制订单号，供前台查询核对。</text>
        </template>
      </template>
      <template v-else>
        <text class="service-copy">蜀道温泉会员中心</text>
        <text class="service-copy">为会员提供公共浴池购票、私汤预约、储值余额查询、订单与票券查询服务。</text>
        <button class="light-button" @tap="phoneInfo">个人信息使用说明</button>
      </template>
    </view>
  </view>
</template>
<style scoped>
.member-service-page { min-height: 100vh; box-sizing: border-box; padding: 28rpx; color: #263f38; background: #f8f6f1; }
.service-panel { padding: 30rpx; border-radius: 26rpx; background: #fff; }
.service-title { display: block; margin-bottom: 26rpx; font-size: 32rpx; font-weight: 600; }
.service-copy { display: block; margin: 22rpx 0; font-size: 26rpx; line-height: 1.9; color: #687a70; }
.contact-text { white-space: pre-wrap; overflow-wrap: anywhere; }
.info-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 24rpx; padding: 24rpx 0; border-bottom: 1rpx solid #eee9df; font-size: 26rpx; }
.info-row > text:last-child { max-width: 70%; text-align: right; overflow-wrap: anywhere; }
.profile-logout-button {
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 84rpx;
  margin: 26rpx 0 0;
  padding: 0;
  border: 1rpx solid #E9D7D2;
  border-radius: 16rpx;
  background: #fff;
  color: #B45E52;
  font-size: 28rpx;
  font-weight: 500;
  line-height: 1.4;
}
.profile-logout-button.profile-logout-pressed { background: #fff6f5; }
.light-button,.logout-button { margin-top: 26rpx; border-radius: 18rpx; font-size: 26rpx; }
.light-button { color: #246b61; background: #edf4ee; }
.logout-button { color: #a34a34; background: #fff5ef; }
button::after { border: 0; }
.service-error { color: #a34a34; font-size: 24rpx; }
</style>
