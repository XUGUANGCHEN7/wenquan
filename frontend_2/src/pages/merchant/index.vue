<script setup>
import { computed, ref } from "vue"
import { onLoad } from "@dcloudio/uni-app"
import { request, showError } from "../../utils/api"
import { formatMoney } from "../../utils/money"
import {
  menuImage,
  merchantCover,
  merchantDescription,
  merchantMeta,
} from "../../utils/presentation"
import {
  useMerchantCart,
  loadCart,
  setItemQuantity,
  clearCart,
} from "../../utils/dining-cart-state"
import { loadLocation } from "../../utils/dining-store"
import LocationBar from "../../components/location-bar.vue"

const merchantId = ref("")
const { cartCount, cartTotalCents, quantityOf } = useMerchantCart(merchantId)
const merchant = ref(null)
const menuItems = ref([])
const loading = ref(true)
const error = ref("")
const activeCategory = ref("人气推荐")

const categories = computed(() => {
  const set = new Set()
  menuItems.value.forEach((item) => {
    if (item.category) set.add(item.category)
  })
  return ["人气推荐", ...set]
})

const visibleItems = computed(() => (
  activeCategory.value === "人气推荐"
    ? menuItems.value
    : menuItems.value.filter((item) => item.category === activeCategory.value)
))

const coverImage = computed(() => (
  merchant.value ? merchantCover(merchant.value, menuItems.value) : "/static/images/merchant-cover.png"
))
const description = computed(() => (
  merchant.value ? merchantDescription(merchant.value, menuItems.value) : "现点现做 · 以商家接单为准"
))
const meta = computed(() => (
  merchant.value ? merchantMeta(merchant.value, menuItems.value) : "商家接单后制作 · 免配送费"
))

const cartTotal = computed(() => formatMoney(cartTotalCents.value))
const showCartBar = computed(() => cartCount.value > 0)

onLoad((options) => {
  loadLocation()
  loadCart()
  merchantId.value = String(options?.merchant_id || "")
  loadMerchant()
})

function asArray(value) {
  return Array.isArray(value) ? value : value && typeof value === "object" ? [value] : []
}

async function loadMerchant() {
  loading.value = true
  error.value = ""
  try {
    const [merchantList, menu] = await Promise.all([
      request("/dining/merchants", { auth: false }),
      request(`/dining/menu?merchant_id=${encodeURIComponent(merchantId.value)}`, { auth: false }),
    ])
    const found = asArray(merchantList).find((item) => item.id === merchantId.value)
    if (!found) {
      error.value = "商家暂不可接单，请返回选择其他商家"
      return
    }
    merchant.value = found
    menuItems.value = asArray(menu).map((item) => ({
      ...item,
      image: menuImage(item),
      price: formatMoney(item.price_cents),
      maxQuantity: item.stock === null || item.stock === undefined ? 50 : Math.max(Number(item.stock) || 0, 0),
      soldOut: !item.available || item.stock === 0,
    }))
  } catch (loadError) {
    error.value = `菜单读取失败：${loadError.message || "请稍后重试"}`
    showError(loadError)
  } finally {
    loading.value = false
  }
}

function changeQuantity(item, delta) {
  const next = Math.max(0, quantityOf(item.id) + delta)
  applyQuantity(item, next)
}

function applyQuantity(item, next) {
  setItemQuantity(item, merchant.value, next)
}

function goCheckout() {
  if (!showCartBar.value) return
  uni.navigateTo({ url: `/pages/checkout/index?merchant_id=${encodeURIComponent(merchantId.value)}` })
}

function clearCartAndBack() {
  clearCart(merchantId.value)
  uni.navigateBack({ fail: () => uni.switchTab({ url: "/pages/room/index" }) })
}
</script>

<template>
  <view class="page merchant-page">
    <view class="merchant-shell">
      <location-bar />

      <view v-if="loading" class="page-loading">
        <wd-loading text="正在读取菜单…" />
      </view>

      <template v-else>
        <template v-if="error">
          <wd-notice-bar
            type="danger"
            :scrollable="false"
            wrapable
            prefix="info-circle"
            :text="error"
            custom-class="merchant-error"
          >
            <template #suffix>
              <wd-button size="mini" variant="text" type="danger" @click="loadMerchant">重试</wd-button>
            </template>
          </wd-notice-bar>

          <view v-if="cartCount > 0" class="error-cart-actions">
            <wd-button size="small" variant="plain" round @click="clearCartAndBack">清空购物车并返回</wd-button>
          </view>
        </template>

        <template v-else>
          <view class="merchant-hero">
            <image class="merchant-cover" :src="coverImage" mode="aspectFill" />
            <view class="merchant-copy">
              <text class="merchant-name">{{ merchant.name }}</text>
              <text class="merchant-desc">{{ description }}</text>
              <text class="merchant-meta">{{ meta }}</text>
            </view>
          </view>

          <view class="merchant-notice">公告：温泉后宜清淡，过敏食材请提前告知商家。</view>

          <view class="menu-layout">
            <scroll-view class="category-rail" scroll-y>
              <view
                v-for="category in categories"
                :key="category"
                class="rail-item"
                :class="{ active: activeCategory === category }"
                @tap="activeCategory = category"
              >
                {{ category }}
              </view>
            </scroll-view>

            <scroll-view class="product-panel" scroll-y>
              <view class="product-list">
                <view v-for="item in visibleItems" :key="item.id" class="product-card">
                  <image class="product-image" :src="item.image" mode="aspectFill" />
                  <view class="product-info">
                    <text class="product-name">{{ item.name }}</text>
                    <text class="product-desc">{{ item.description || "现点现做" }}</text>
                    <view class="product-bottom">
                      <text class="product-price">¥{{ item.price }}</text>
                      <text v-if="item.soldOut" class="soldout-tag">售罄</text>
                      <view v-else class="stepper">
                        <view
                          v-if="quantityOf(item.id) > 0"
                          class="stepper-btn stepper-btn--minus"
                          @tap.stop="changeQuantity(item, -1)"
                        >
                          <wd-icon name="minus" size="20rpx" color="#1f5b4d" />
                        </view>
                        <text v-if="quantityOf(item.id) > 0" class="stepper-count">{{ quantityOf(item.id) }}</text>
                        <view class="stepper-btn stepper-btn--plus" @tap.stop="changeQuantity(item, 1)">
                          <wd-icon name="plus" size="20rpx" color="#ffffff" />
                        </view>
                      </view>
                    </view>
                  </view>
                </view>
                <wd-empty v-if="!visibleItems.length" tip="该分类暂无菜品" icon-size="120rpx" />
              </view>
            </scroll-view>
          </view>
        </template>
      </template>
    </view>

    <view v-if="showCartBar && !error" class="cart-bar">
      <view class="cart-left">
        <view class="cart-icon-wrap">
          <image class="cart-icon" src="/static/images/cart-white.png" mode="aspectFit" />
          <view class="cart-badge">{{ cartCount }}</view>
        </view>
        <view class="cart-total">
          <text class="cart-amount">¥{{ cartTotal }}</text>
          <text class="cart-sub">已选 {{ cartCount }} 件 · 免配送费</text>
        </view>
      </view>
      <wd-button type="primary" round custom-class="cart-checkout" @click="goCheckout">去结算</wd-button>
    </view>
  </view>
</template>

<style>
@import "./style.css";
</style>
