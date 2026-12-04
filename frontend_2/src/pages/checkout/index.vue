<script setup>
import { computed, ref } from "vue"
import { onLoad } from "@dcloudio/uni-app"
import { useDialog } from "@wot-ui/ui"
import { request, payOrder, showError } from "../../utils/api"
import config from "../../config.js"
import { getToken } from "../../utils/session"
import { formatMoney } from "../../utils/money"
import { menuImage } from "../../utils/presentation"
import {
  useMerchantCart,
  clearCart,
  loadCart,
} from "../../utils/dining-cart-state"
import {
  diningLocation,
  isPublicRestaurant,
  loadLocation,
  setPrivateRoom,
} from "../../utils/dining-store"
import LocationBar from "../../components/location-bar.vue"

const loading = ref(true)
const merchantId = ref("")
const { cart, cartLines, cartCount, cartTotalCents } = useMerchantCart(merchantId)
const submitting = ref(false)
const memberLoggedIn = ref(false)
const balanceCents = ref(null)
const balanceError = ref("")
const paymentMethod = ref("WECHAT")
const utensilCount = ref(2)
const remark = ref("")
const dialog = useDialog()

const items = computed(() => cartLines.value.map((line) => ({
  ...line.product,
  quantity: line.quantity,
  image: menuImage(line.product),
  price: formatMoney(line.product.price_cents),
})))
const count = computed(() => cartCount.value)
const merchantName = computed(() => cart.value.merchantName || "商家")
const totalText = computed(() => formatMoney(cartTotalCents.value))
const paymentLabel = computed(() => (paymentMethod.value === "BALANCE" ? "会员余额支付" : "微信支付"))
const balanceAvailable = computed(() => (
  memberLoggedIn.value && balanceCents.value !== null && balanceCents.value >= cartTotalCents.value
))
const balanceText = computed(() => {
  if (!memberLoggedIn.value) return "登录后可用"
  if (balanceError.value) return "余额读取失败"
  if (balanceCents.value === null) return "余额加载中…"
  return `可用余额 ¥${formatMoney(balanceCents.value)}`
})
const targetDetail = computed(() => {
  if (isPublicRestaurant.value) return "到店取餐 · 具体桌号以商家确认为准"
  return diningLocation.canOrder
    ? "送至房间门口 · 请再次确认房号"
    : (diningLocation.message || "当前房间暂不可下单")
})
const canPay = computed(() => (
  !loading.value
  && items.value.length > 0
  && !submitting.value
  && (isPublicRestaurant.value || diningLocation.canOrder)
  && (paymentMethod.value === "WECHAT" || balanceAvailable.value)
))
const payButtonText = computed(() => {
  if (!isPublicRestaurant.value && !diningLocation.canOrder) return "当前不可下单"
  return "确认支付"
})

onLoad(async (options) => {
  loadLocation()
  loadCart()
  merchantId.value = String(options?.merchant_id || "")
  memberLoggedIn.value = Boolean(getToken())
  if (!items.value.length) {
    loading.value = false
    return
  }
  await Promise.all([refreshRoomContext(), loadBalance()])
  loading.value = false
})

async function refreshRoomContext() {
  if (isPublicRestaurant.value || !diningLocation.roomCode) return
  try {
    const context = await request(`/dining/room-context/${diningLocation.roomCode}`, { auth: false })
    setPrivateRoom({
      roomCode: diningLocation.roomCode,
      roomNumber: context.room_number,
      canOrder: context.can_order,
      message: context.message || "",
    })
  } catch (error) {
    setPrivateRoom({
      roomCode: diningLocation.roomCode,
      roomNumber: diningLocation.roomNumber,
      canOrder: false,
      message: error.message || "房间状态读取失败",
    })
  }
}

async function loadBalance() {
  if (!memberLoggedIn.value) return
  try {
    const wallet = await request("/wallet/balance")
    if (Number.isInteger(wallet?.available_cents) && wallet.available_cents >= 0) {
      balanceCents.value = wallet.available_cents
    } else {
      balanceError.value = "余额数据暂不可用"
    }
  } catch (error) {
    balanceError.value = error.message || "余额加载失败"
  }
}

async function handleLocationChange(payload) {
  if (payload?.type === "room") await refreshRoomContext()
}

function selectPayment(method) {
  if (method === "BALANCE" && !balanceAvailable.value) {
    if (!memberLoggedIn.value) {
      uni.showToast({ title: "请先在“我的”页登录会员", icon: "none" })
      return
    }
    if (balanceCents.value === null && !balanceError.value) {
      uni.showToast({ title: "余额加载中，请稍后重试", icon: "none" })
      return
    }
    uni.showToast({ title: "会员余额不足，请使用微信支付", icon: "none" })
    return
  }
  paymentMethod.value = method
}

function changeUtensils(delta) {
  utensilCount.value = Math.max(0, Math.min(10, utensilCount.value + delta))
}

function goOrdering() {
  uni.switchTab({ url: "/pages/room/index" })
}

async function submit() {
  if (loading.value || submitting.value) return
  if (!items.value.length) {
    uni.showToast({ title: "购物车为空", icon: "none" })
    return
  }
  if (!isPublicRestaurant.value && !diningLocation.canOrder) {
    uni.showToast({ title: diningLocation.message || "当前房间暂不可下单", icon: "none" })
    return
  }
  if (paymentMethod.value === "BALANCE" && !balanceAvailable.value) {
    uni.showToast({ title: "会员余额不足，请使用微信支付", icon: "none" })
    return
  }
  submitting.value = true
  const submittedMerchantId = merchantId.value
  try {
    // 公共餐厅不选择餐具，私汤房保存顾客选择的份数；remark 仍为后续接入字段。
    // 公共餐厅不绑定房间，一期统一按“到店取餐”履约；桌号/取餐点字段规则待业务确认。
    const order = await request("/dining/orders", {
      method: "POST",
      data: {
        ...(isPublicRestaurant.value
          ? { dining_scene: "PUBLIC_RESTAURANT", fulfillment_target: "到店取餐" }
          : { dining_scene: "PRIVATE_ROOM", room_code: diningLocation.roomCode }),
        items: cartLines.value.map((line) => ({
          menu_item_id: line.product.id,
          quantity: line.quantity,
        })),
        remark: remark.value.trim(),
        ...(!isPublicRestaurant.value ? { utensils: utensilCount.value } : {}),
      },
    })
    const stored = uni.getStorageSync("dining_order_nos") || []
    uni.setStorageSync("dining_order_nos", [...new Set([order.order_no, ...stored])].slice(0, 50))
    const paid = await payOrder(order.order_no, paymentMethod.value)
    clearCart(submittedMerchantId)
    const exception = paid.fulfillment_status === "EXCEPTION"
    await dialog.alert({
      title: exception ? "支付已确认，等待前台处理" : "下单成功",
      msg: `取餐号：${order.pickup_no}\n` + (exception
        ? "当前订单暂时无法履约，已进入人工异常队列，未自动退款。"
        : (isPublicRestaurant.value
          ? "公共餐厅订单已提交，请到店取餐。"
          : `送至 ${diningLocation.roomNumber} 号私汤房。`) + (paymentMethod.value === "WECHAT" && config.development ? "（开发 Mock 支付）" : "")),
      confirmButtonText: "查看订单",
    })
    uni.switchTab({ url: "/pages/orders/index" })
  } catch (error) {
    showError(error)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <view class="page checkout-page">
    <view v-if="loading" class="checkout-loading">
      <wd-loading text="正在确认订单…" />
    </view>

    <template v-else-if="!items.length">
      <wd-empty tip="购物车还是空的" icon-size="140rpx" custom-class="checkout-empty">
        <template #bottom>
          <wd-button type="primary" round custom-class="empty-action" @click="goOrdering">去点餐</wd-button>
        </template>
      </wd-empty>
    </template>

    <template v-else>
      <location-bar dark :detail="targetDetail" @change="handleLocationChange" />

      <wd-notice-bar
        v-if="isPublicRestaurant"
        type="info"
        :scrollable="false"
        wrapable
        prefix="info-circle"
        text="公共餐厅订单按到店取餐处理，具体桌号以商家现场确认为准。"
        custom-class="public-notice"
      />

      <view class="checkout-card order-card">
        <view class="order-card-head">
          <text class="order-merchant">{{ merchantName }}</text>
          <text class="order-count">共 {{ count }} 件</text>
        </view>
        <view v-for="item in items" :key="item.id" class="checkout-item">
          <image class="item-image" :src="item.image" mode="aspectFill" />
          <view class="item-copy">
            <text class="item-name">{{ item.name }}</text>
            <text class="item-desc">{{ item.description || "现点现做" }}</text>
          </view>
          <view class="item-side">
            <text class="item-price">¥{{ item.price }}</text>
            <text class="item-qty">×{{ item.quantity }}</text>
          </view>
        </view>
      </view>

      <view class="checkout-card option-card">
        <view v-if="!isPublicRestaurant" class="option-row">
          <view class="option-copy">
            <text class="option-title">餐具份数</text>
            <text class="option-sub">按实际用餐人数选择</text>
          </view>
          <view class="mini-stepper">
            <view class="mini-btn" @tap="changeUtensils(-1)">
              <wd-icon name="minus" size="18rpx" color="#1f5b4d" />
            </view>
            <text class="mini-count">{{ utensilCount }} 份</text>
            <view class="mini-btn mini-btn--plus" @tap="changeUtensils(1)">
              <wd-icon name="plus" size="18rpx" color="#ffffff" />
            </view>
          </view>
        </view>
        <view class="option-row option-row--remark">
          <view class="option-copy">
            <text class="option-title">订单备注</text>
            <text class="option-sub">口味、忌口等</text>
          </view>
          <input v-model="remark" class="remark-input" placeholder="选填" maxlength="60" />
        </view>
      </view>

      <view class="checkout-card pay-card">
        <view class="card-head">
          <text class="card-title">支付方式</text>
          <text class="card-sub">请选择一种</text>
        </view>
        <view class="payment-row" @tap="selectPayment('WECHAT')">
          <view class="pay-icon pay-icon--wechat" aria-hidden="true">
            <view class="wechat-bubble bubble-back" />
            <view class="wechat-bubble bubble-front" />
          </view>
          <view class="pay-copy">
            <text class="pay-title">微信支付</text>
            <text class="pay-sub">支付结果以服务端确认为准</text>
          </view>
          <wd-icon
            :name="paymentMethod === 'WECHAT' ? 'check-circle-radio-fill' : 'uncheck-circle'"
            size="40rpx"
            :color="paymentMethod === 'WECHAT' ? '#1f5b4d' : '#c5ccc8'"
          />
        </view>
        <view class="payment-row" @tap="selectPayment('BALANCE')">
          <view class="pay-icon pay-icon--balance" aria-hidden="true">
            <view class="wallet-outline"><view class="wallet-clasp" /></view>
          </view>
          <view class="pay-copy">
            <text class="pay-title">会员余额支付</text>
            <text class="pay-sub">{{ balanceText }}</text>
          </view>
          <wd-icon
            :name="paymentMethod === 'BALANCE' ? 'check-circle-radio-fill' : 'uncheck-circle'"
            size="40rpx"
            :color="paymentMethod === 'BALANCE' ? '#1f5b4d' : '#c5ccc8'"
          />
        </view>
        <text v-if="memberLoggedIn && !balanceAvailable" class="pay-hint">余额不足时，请切换为微信支付</text>
      </view>

      <view class="checkout-card amount-card">
        <view class="amount-row"><text>商品金额</text><text>¥{{ totalText }}</text></view>
        <view class="amount-row amount-total"><text>合计</text><text>¥{{ totalText }}</text></view>
        <text class="amount-note">本单仅结算{{ merchantName }}，其他商家需分别下单。</text>
      </view>

      <view class="pay-bar">
        <view class="pay-bar-copy">
          <text class="pay-bar-label">合计</text>
          <text class="pay-bar-total">¥{{ totalText }}</text>
          <text class="pay-bar-method">{{ paymentLabel }}</text>
        </view>
        <wd-button
          type="primary"
          round
          :loading="submitting"
          :disabled="!canPay || submitting"
          custom-class="pay-submit"
          @click="submit"
        >
          {{ payButtonText }}
        </wd-button>
      </view>
    </template>

    <wd-dialog />
  </view>
</template>

<style>
@import "./style.css";
</style>
