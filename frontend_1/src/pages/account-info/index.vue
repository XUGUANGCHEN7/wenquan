<script setup>
import { ref } from "vue"
import { onLoad } from "@dcloudio/uni-app"

const agreement = ref(false)
onLoad(options => {
  agreement.value = options.document === "agreement"
  if (agreement.value) uni.setNavigationBarTitle({ title: "用户协议" })
})
</script>

<template>
  <view class="info-page">
    <text class="title">{{ agreement ? "用户协议" : "手机号使用说明" }}</text>
    <text v-if="agreement">会员可在小程序中使用公共浴池购票、私汤预约、储值余额查询、订单与票券查询服务。预约库存、价格和时间以预约页面及服务端最终确认为准。</text>
    <text>购票与点餐小程序共用会员号。你明确同意关联并通过微信手机号授权核验后，可关联本人在另一小程序的会员账户，保留原昵称、订单和余额；不会自动合并两个已有会员账户。</text>
    <text>注册会员时，我们通过微信手机号授权验证号码，用于建立会员身份、关联本人购票、私汤预约和储值账户。</text>
    <text>手机号必须由你主动授权。拒绝授权不会创建会员，你可以退出或稍后重试；完成注册后才能使用购票会员服务。</text>
    <text>昵称为选填项，不作为登录凭证。会员中心仅展示脱敏手机号，余额及订单须经服务端验证本人登录身份后访问。</text>
    <text>退出登录会撤销当前登录会话，不会删除已购买订单或清空储值余额。手机号冲突、变更或账户资料问题请联系园区前台核验处理。</text>
    <text>微信平台的个人信息授权提示和小程序后台公示的隐私保护指引同时适用。</text>
  </view>
</template>

<style scoped>
.info-page { padding:44rpx 36rpx; background:#f8f6f1; min-height:100vh; box-sizing:border-box; }
text { display:block; color:#40574d; font-size:28rpx; line-height:1.9; margin-bottom:30rpx; }
.title { font-size:38rpx; font-weight:600; color:#243d34; }
</style>
