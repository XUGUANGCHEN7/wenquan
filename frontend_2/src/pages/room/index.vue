<script setup>
import { computed, ref } from "vue"
import { onLoad, onShow } from "@dcloudio/uni-app"
import { request, showError } from "../../utils/api"
import { parseRoomCode } from "../../utils/room-code"
import { formatMoney } from "../../utils/money"
import {
  menuImage,
  merchantCover,
  merchantDescription,
} from "../../utils/presentation"
import { loadLocation, diningLocation, setPrivateRoom } from "../../utils/dining-store"
import { loadCart, cartCountFor, cartSummaries, totalCartCount } from "../../utils/dining-cart-state"
import LocationBar from "../../components/location-bar.vue"

const loading = ref(true)
const loadError = ref("")
const rooms = ref([])
const merchants = ref([])
const menuItems = ref([])
const keyword = ref("")

const merchantCards = computed(() => merchants.value.map((merchant) => ({
  ...merchant,
  cover: merchantCover(merchant, menuItems.value),
  description: merchantDescription(merchant, menuItems.value),
  cartCount: cartCountFor(merchant.id),
})))

const filteredMerchants = computed(() => {
  const query = keyword.value.trim()
  return merchantCards.value.filter((merchant) => {
    const queryMatch = !query || merchant.name.includes(query) || menuItems.value.some((item) => (
      item.merchant_id === merchant.id
      && (item.name.includes(query) || (item.description || "").includes(query))
    ))
    return queryMatch
  })
})

const matchedItems = computed(() => {
  const query = keyword.value.trim()
  if (!query) return []
  return menuItems.value
    .filter((item) => item.name.includes(query) || (item.description || "").includes(query))
    .slice(0, 8)
    .map((item) => ({
      ...item,
      merchantName: merchants.value.find((merchant) => merchant.id === item.merchant_id)?.name || "商家",
    }))
})

const hasSearch = computed(() => Boolean(keyword.value.trim()))
const emptyTip = computed(() => {
  if (hasSearch.value) return "没有找到相关商家或菜品"
  return "暂无营业商家"
})

onLoad((options) => {
  loadLocation()
  loadCart()
  if (options?.scene || options?.q) {
    const code = parseRoomCode(options)
    diningLocation.roomCode = code
    setPrivateRoom({ roomCode: code, roomNumber: "", canOrder: false })
  }
  loadHome()
})

onShow(() => {
  if (!loading.value) return loadHome()
})

function asArray(value) {
  return Array.isArray(value) ? value : value && typeof value === "object" ? [value] : []
}

async function loadHome() {
  loading.value = true
  loadError.value = ""
  const [roomsResult, merchantsResult, menuResult] = await Promise.allSettled([
    request("/dining/rooms", { auth: false }),
    request("/dining/merchants", { auth: false }),
    request("/dining/menu", { auth: false }),
  ])
  const errors = []
  if (roomsResult.status === "rejected") errors.push(`房间：${roomsResult.reason?.message || "请求失败"}`)
  if (merchantsResult.status === "rejected") errors.push(`商家：${merchantsResult.reason?.message || "请求失败"}`)
  if (menuResult.status === "rejected") errors.push(`菜单：${menuResult.reason?.message || "请求失败"}`)

  rooms.value = roomsResult.status === "fulfilled" ? asArray(roomsResult.value) : []
  merchants.value = merchantsResult.status === "fulfilled" ? asArray(merchantsResult.value) : []
  menuItems.value = menuResult.status === "fulfilled" ? asArray(menuResult.value).map((item) => ({
    ...item,
    image: menuImage(item),
    price: formatMoney(item.price_cents),
    maxQuantity: item.stock === null || item.stock === undefined ? 50 : Math.max(Number(item.stock) || 0, 0),
    soldOut: !item.available || item.stock === 0,
  })) : []

  loadError.value = errors.length ? `${errors.join("；")}。请确认后端已启动并检查网络。` : ""
  if (errors.length) showError(new Error(errors[0]))
  await refreshLocation()
  loading.value = false
}

async function refreshLocation() {
  if (diningLocation.scene === "PUBLIC_RESTAURANT") return
  const code = diningLocation.roomCode
  if (!code) return
  try {
    const context = await request(`/dining/room-context/${code}`, { auth: false })
    setPrivateRoom({
      roomCode: code,
      roomNumber: context.room_number,
      canOrder: context.can_order,
      message: context.message || "",
    })
    rooms.value = rooms.value.map((room) => (
      room.room_code === code
        ? { ...room, room_number: context.room_number, can_order: context.can_order }
        : room
    ))
  } catch (error) {
    setPrivateRoom({
      roomCode: code,
      roomNumber: diningLocation.roomNumber,
      canOrder: false,
      message: error.message || "房间状态读取失败",
    })
  }
}

async function handleLocationChange(payload) {
  if (payload?.type === "room") await refreshLocation()
}

function goMerchant(merchantId) {
  if (!merchantId) return
  uni.navigateTo({ url: `/pages/merchant/index?merchant_id=${encodeURIComponent(merchantId)}` })
}

function commitSearch() {
  // 商家与菜品随输入实时过滤；键盘“搜索”与右侧“搜索”按钮只负责收起键盘。
  uni.hideKeyboard()
}

</script>

<template>
  <view class="page home-page">
    <view class="home-shell">
      <location-bar compact :rooms="rooms" @change="handleLocationChange" />

      <wd-search
        v-model="keyword"
        placeholder="搜索商家、菜品"
        cancel-txt="搜索"
        variant="filled"
        focus-when-clear
        custom-class="home-search"
        @search="commitSearch"
        @cancel="commitSearch"
      />

      <view v-if="!hasSearch" class="hero-card">
        <image class="hero-banner" src="/static/images/hero-banner.jpg" mode="aspectFill" />
      </view>

      <wd-notice-bar
        v-if="loadError"
        type="danger"
        :scrollable="false"
        wrapable
        prefix="info-circle"
        :text="loadError"
        custom-class="home-error"
      >
        <template #suffix>
          <wd-button size="mini" variant="text" type="danger" @click="loadHome">重新加载</wd-button>
        </template>
      </wd-notice-bar>

      <view v-if="loading" class="home-loading">
        <wd-loading text="正在准备菜单…" />
      </view>

      <template v-else>
        <view class="section-head">
          <view>
            <text class="section-title">{{ hasSearch ? "搜索结果" : "全部商家" }}</text>
            <text class="section-sub">
              {{ hasSearch ? `${filteredMerchants.length} 家商家 · ${matchedItems.length} 道菜品` : `${merchantCards.length} 家营业中` }}
            </text>
          </view>
          <view v-if="totalCartCount > 0" class="cart-tip">
            <text>已选 {{ cartSummaries.length }} 家 · {{ totalCartCount }} 件</text>
          </view>
        </view>

        <view v-if="hasSearch && matchedItems.length" class="search-block">
          <text class="search-block-title">相关菜品</text>
          <view
            v-for="item in matchedItems"
            :key="item.id"
            class="dish-result"
            @tap="goMerchant(item.merchant_id)"
          >
            <image class="dish-thumb" :src="item.image" mode="aspectFill" />
            <view class="dish-copy">
              <text class="dish-name">{{ item.name }}</text>
              <text class="dish-desc">{{ item.merchantName }} · {{ item.description || "现点现做" }}</text>
            </view>
            <text class="dish-price">¥{{ item.price }}</text>
          </view>
        </view>

        <view class="merchant-list">
          <view
            v-for="merchant in filteredMerchants"
            :key="merchant.id"
            class="merchant-card"
            @tap="goMerchant(merchant.id)"
          >
            <image class="merchant-cover" :src="merchant.cover" mode="aspectFill" />
            <view class="merchant-info">
              <text class="merchant-name">{{ merchant.name }}</text>
              <text class="merchant-desc">{{ merchant.description }}</text>
              <text v-if="merchant.cartCount > 0" class="merchant-cart-count">已选 {{ merchant.cartCount }} 件</text>
            </view>
            <view class="merchant-arrow">
              <wd-icon name="arrow-right" size="24rpx" color="#9aa39d" />
            </view>
          </view>
          <wd-empty
            v-if="!filteredMerchants.length"
            :tip="emptyTip"
            icon-size="120rpx"
          />
        </view>
      </template>
    </view>
  </view>
</template>

<style>
@import "./style.css";
</style>
