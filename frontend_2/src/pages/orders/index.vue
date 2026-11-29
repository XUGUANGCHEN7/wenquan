<script setup>
import { computed, ref } from "vue"
import { onHide, onShow } from "@dcloudio/uni-app"
import { request } from "../../utils/api"
import { getToken } from "../../utils/session"
import { formatMoney } from "../../utils/money"

const statusNames = {
  NOT_READY: "待支付",
  QUEUED: "等待商家接单",
  ACCEPTED: "商家已接单",
  PREPARING: "制作中",
  DELIVERED: "已送达",
  EXCEPTION: "前台人工处理中",
  CANCELLED: "已取消",
  REFUNDED: "已退款",
  CLOSED: "已关闭",
}
const statusTagTypes = {
  NOT_READY: "warning",
  QUEUED: "primary",
  ACCEPTED: "primary",
  PREPARING: "primary",
  DELIVERED: "success",
  EXCEPTION: "danger",
  CANCELLED: "default",
  REFUNDED: "default",
  CLOSED: "default",
}
const activeStatuses = new Set(["NOT_READY", "QUEUED", "ACCEPTED", "PREPARING", "EXCEPTION"])
const filters = [
  { key: "ALL", label: "全部" },
  { key: "ACTIVE", label: "进行中" },
  { key: "DONE", label: "已完成" },
]
const loading = ref(true)
const orders = ref([])
const errorMessage = ref("")
const filter = ref("ALL")
let generation = 0

const visibleOrders = computed(() => {
  if (filter.value === "ALL") return orders.value
  const wantActive = filter.value === "ACTIVE"
  return orders.value.filter((order) => activeStatuses.has(order.fulfillment_status) === wantActive)
})

onShow(() => {
  const storedFilter = uni.getStorageSync("dining_order_filter")
  if (storedFilter === "ALL" || storedFilter === "ACTIVE" || storedFilter === "DONE") filter.value = storedFilter
  uni.removeStorageSync("dining_order_filter")
  loadOrders()
})
onHide(() => { generation++ })

async function loadOrders() {
  const version = ++generation
  loading.value = true
  errorMessage.value = ""
  const stored = uni.getStorageSync("dining_order_nos")
  let orderNos = Array.isArray(stored) ? stored.filter((value) => typeof value === "string") : []
  let syncError = ""

  if (getToken()) {
    try {
      const memberOrders = await request("/orders")
      if (!Array.isArray(memberOrders)) throw new Error("会员订单数据格式异常")
      orderNos = [...new Set([
        ...orderNos,
        ...memberOrders.filter((item) => item.order_type === "FOOD").map((item) => item.order_no),
      ])]
    } catch (error) {
      syncError = `会员订单同步失败：${error.message || "请稍后重试"}`
    }
  }

  const uniqueOrderNos = [...new Set(orderNos)].filter(Boolean)
  const records = await Promise.all(uniqueOrderNos.map(async (orderNo) => {
    try {
      return { order: await request(`/dining/orders/${orderNo}`) }
    } catch (error) {
      return { error }
    }
  }))
  if (version !== generation) return

  const loaded = []
  let failedCount = 0
  for (const record of records) {
    if (!record.order) {
      failedCount++
      continue
    }
    const order = record.order
    const rawItems = Array.isArray(order.items) ? order.items : []
    const isPublic = order.dining_scene === "PUBLIC_RESTAURANT"
    const roomNumber = order.room_number || String(order.room_id || "").replace(/^room-/, "") || "--"
    loaded.push({
      ...order,
      amount: formatMoney(order.amount_cents),
      statusName: statusNames[order.fulfillment_status] || "状态待确认",
      statusType: statusTagTypes[order.fulfillment_status] || "default",
      items: rawItems.map((line) => ({ ...line, price: formatMoney(line.unit_price_cents) })),
      itemCount: rawItems.reduce((sum, line) => sum + (Number(line.quantity) || 0), 0),
      sceneLabel: isPublic ? "公共餐厅" : "送餐房间",
      locationLabel: isPublic
        ? (order.location_label || "公共餐厅 · 到店取餐")
        : `${roomNumber} 号私汤房`,
      exceptionReason: order.exception_reason || "订单需要前台人工核实",
    })
  }
  orders.value = loaded
  const messages = []
  if (syncError) messages.push(syncError)
  if (failedCount) messages.push(loaded.length ? `${failedCount} 笔订单暂时无法读取` : "订单加载失败，请稍后重试")
  errorMessage.value = messages.join("；")
  loading.value = false
}

function goRoom() {
  uni.switchTab({ url: "/pages/room/index" })
}
</script>

<template>
  <view class="page orders-page">
    <view class="orders-head">
      <text class="eyebrow">私汤点餐 · 订单记录</text>
      <text class="page-title">我的订单</text>
      <text class="orders-sub">查看商家接单、制作与送达进度</text>
    </view>

    <view class="order-filters">
      <view
        v-for="item in filters"
        :key="item.key"
        class="order-filter"
        :class="{ active: filter === item.key }"
        @tap="filter = item.key"
      >
        {{ item.label }}
      </view>
    </view>

    <view v-if="loading" class="orders-loading">
      <wd-loading text="正在读取订单…" />
    </view>

    <wd-empty v-else-if="errorMessage && !orders.length" tip="订单暂时无法读取" custom-class="orders-empty">
      <template #bottom>
        <text class="orders-empty-desc">{{ errorMessage }}</text>
        <wd-button type="primary" round custom-class="orders-empty-action" @click="loadOrders">重新加载</wd-button>
      </template>
    </wd-empty>

    <wd-empty v-else-if="!orders.length" tip="还没有点餐订单" custom-class="orders-empty">
      <template #bottom>
        <text class="orders-empty-desc">完成点餐后，可在这里查看制作与送达状态。会员登录后也可查询账号订单。</text>
        <wd-button type="primary" round custom-class="orders-empty-action" @click="goRoom">去点餐</wd-button>
      </template>
    </wd-empty>

    <template v-else>
      <wd-notice-bar
        v-if="errorMessage"
        type="warning"
        :scrollable="false"
        wrapable
        prefix="info-circle"
        :text="errorMessage"
        custom-class="orders-warning"
      >
        <template #suffix>
          <wd-button size="mini" variant="text" type="warning" @click="loadOrders">重试</wd-button>
        </template>
      </wd-notice-bar>

      <view v-for="order in visibleOrders" :key="order.order_no" class="order-card">
        <view class="order-head">
          <view class="order-target">
            <text class="order-kicker">{{ order.sceneLabel }}</text>
            <text class="order-location">{{ order.locationLabel }}</text>
          </view>
          <wd-tag :type="order.statusType" variant="light" round>{{ order.statusName }}</wd-tag>
        </view>
        <view class="order-meta">私汤餐饮 · 共 {{ order.itemCount }} 件商品</view>
        <view class="order-pickup">取餐号 {{ order.pickup_no }}</view>
        <view v-if="order.dining_scene === 'PRIVATE_ROOM' && order.utensils != null" class="order-meta">餐具 {{ order.utensils }} 份</view>
        <view v-for="(line, index) in order.items" :key="line.name_snapshot + '-' + index" class="order-line">
          <text>{{ line.name_snapshot }} × {{ line.quantity }}</text>
          <text>¥{{ line.price }}</text>
        </view>
        <view class="order-total">
          <text>订单合计</text>
          <text>¥{{ order.amount }}</text>
        </view>
        <text class="order-no">订单号 {{ order.order_no }}</text>
        <wd-notice-bar
          v-if="order.fulfillment_status === 'EXCEPTION'"
          type="danger"
          :scrollable="false"
          wrapable
          prefix="info-circle"
          :text="order.exceptionReason + '。订单未自动退款，请联系前台处理。'"
          custom-class="order-exception"
        />
      </view>

      <wd-empty v-if="!visibleOrders.length" tip="当前筛选下没有订单" icon-size="120rpx" />
    </template>
  </view>
</template>

<style>
@import "./style.css";
</style>
