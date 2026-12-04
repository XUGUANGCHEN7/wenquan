<script setup>
import { computed, onMounted, ref } from "vue"
import { request } from "../utils/api"
import {
  diningLocation,
  locationTitle,
  locationHint,
  loadLocation,
  requestRoomContext,
  ROOM_ORDERING_HINT,
  setPrivateRoom,
  setPublicRestaurant,
} from "../utils/dining-store"

const props = defineProps({
  dark: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  detail: { type: String, default: "" },
  headerTitle: { type: String, default: "" },
  showBack: { type: Boolean, default: false },
})
const emit = defineEmits(["change", "back"])

const localRooms = ref([])
const visible = ref(false)
const pickerValue = ref([])
const checking = ref(false)

const options = computed(() => [
  ...localRooms.value.filter((room) => room.can_order === true).map((room) => ({
    label: `私汤房 · ${room.room_number}`,
    value: `ROOM:${room.room_code}`,
    type: "room",
    room,
  })),
  { label: "公共餐厅 · 到店取餐", value: "PUBLIC", type: "public" },
])
const currentValue = computed(() => (
  diningLocation.scene === "PUBLIC_RESTAURANT" ? "PUBLIC" : `ROOM:${diningLocation.roomCode}`
))
const displayHint = computed(() => props.detail || locationHint.value)
const headerInset = computed(() => {
  if (!props.headerTitle) return undefined
  const capsule = uni.getMenuButtonBoundingClientRect?.()
  const statusBarHeight = uni.getWindowInfo?.()?.statusBarHeight || 0
  const height = capsule?.bottom > statusBarHeight ? capsule.bottom + 4 : statusBarHeight
  return { paddingTop: `${height}px` }
})

onMounted(loadLocation)

async function open() {
  if (checking.value) return
  checking.value = true
  try {
    const rooms = await request("/dining/rooms", { auth: false })
    localRooms.value = Array.isArray(rooms) ? rooms : []
  } catch (error) {
    localRooms.value = []
    uni.showToast({ title: "房间列表读取失败，可选择公共餐厅", icon: "none" })
  } finally {
    checking.value = false
  }
  pickerValue.value = options.value.some((item) => item.value === currentValue.value) ? [currentValue.value] : []
  visible.value = true
}

async function confirm(event) {
  if (checking.value) return
  const value = Array.isArray(event?.value) ? event.value[0] : event?.value
  const option = options.value.find((item) => item.value === value)
  if (!option) return
  if (option.type === "public") {
    setPublicRestaurant()
    emit("change", { type: "public" })
    return
  }
  const roomCode = option.room.room_code
  checking.value = true
  try {
    const room = await requestRoomContext(roomCode)
    if (room.can_order !== true) {
      uni.showToast({ title: room.message || ROOM_ORDERING_HINT, icon: "none" })
      return
    }
    setPrivateRoom({ roomCode, roomNumber: room.room_number, canOrder: true })
    emit("change", { type: "room", room })
  } catch {
    uni.showToast({ title: "房间状态读取失败，请重新选择", icon: "none" })
  } finally {
    checking.value = false
  }
}
</script>

<template>
  <view :class="['location-bar-wrap', { 'location-header': headerTitle }]" :style="headerInset">
    <view v-if="headerTitle" class="location-header-title">
      <button v-if="showBack" class="location-back" aria-label="返回" @tap="emit('back')">
        <wd-icon name="arrow-left" size="32rpx" />
      </button>
      <wd-icon v-else name="store" size="35rpx" />
      <text>{{ headerTitle }}</text>
    </view>
    <view :class="['location-bar', { 'location-bar--dark': dark, 'location-bar--compact': compact }]" @tap="open">
      <view class="location-main">
        <view class="location-icon">
          <wd-icon name="location" size="30rpx" :color="dark ? '#e8d8ba' : '#1f5b4d'" />
        </view>
        <view class="location-copy">
          <text v-if="dark && !compact" class="location-kicker">{{ diningLocation.scene === "PUBLIC_RESTAURANT" ? "公共餐厅点餐" : "送餐到房" }}</text>
          <text class="location-title">{{ locationTitle }}</text>
          <text v-if="!compact" class="location-hint">{{ displayHint }}</text>
        </view>
      </view>
      <view class="location-switch">
        <text v-if="!headerTitle">{{ dark ? "修改" : "切换位置" }}</text>
        <wd-icon :name="headerTitle ? 'arrow-down' : 'arrow-right'" size="22rpx" :color="dark ? '#e8d8ba' : '#1f5b4d'" />
      </view>
    </view>
    <wd-picker
      v-model="pickerValue"
      v-model:visible="visible"
      :columns="options"
      value-key="value"
      label-key="label"
      title="切换位置"
      :z-index="50"
      @confirm="confirm"
    />
  </view>
</template>

<style scoped>
.location-bar-wrap { width: 100%; }
.location-bar {
  min-height: 104rpx;
  padding: 20rpx 24rpx;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  border-radius: 24rpx;
  color: var(--sn-green-deep);
  background: var(--sn-green-soft);
}
.location-bar--compact { box-sizing: border-box; min-height: 84rpx; padding: 16rpx 20rpx; }
.location-bar--dark {
  color: #f7f1e5;
  background: linear-gradient(135deg, #123f35 0%, #1f5b4d 60%, #2c6f5e 100%);
  box-shadow: 0 18rpx 40rpx rgba(18, 63, 53, 0.18);
}
.location-main { min-width: 0; display: flex; align-items: center; gap: 14rpx; }
.location-icon { width: 42rpx; height: 42rpx; display: flex; align-items: center; justify-content: center; }
.location-copy { min-width: 0; display: flex; flex-direction: column; gap: 6rpx; }
.location-kicker { color: rgba(232, 216, 186, 0.85); font-size: 17rpx; letter-spacing: 2rpx; line-height: 1.4; }
.location-title { font-size: 27rpx; font-weight: 650; line-height: 1.3; overflow-wrap: anywhere; }
.location-bar--dark .location-title { font: 600 34rpx/1.3 "STSong", "Songti SC", serif; }
.location-hint { color: var(--sn-muted); font-size: 19rpx; line-height: 1.4; overflow-wrap: anywhere; }
.location-bar--dark .location-hint { color: rgba(247, 241, 229, 0.66); }
.location-switch { flex: none; display: flex; align-items: center; gap: 6rpx; color: var(--sn-green); font-size: 21rpx; }
.location-bar--dark .location-switch { color: #e8d8ba; }
.location-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14rpx;
  padding: 0 var(--garden-gutter) 12rpx;
  border-bottom: 1px solid var(--sn-line);
}
.location-header-title {
  flex: 1;
  min-width: 0;
  min-height: 68rpx;
  display: flex;
  align-items: center;
  gap: 10rpx;
  color: var(--sn-green-deep);
  font: 600 32rpx/1.25 var(--garden-display);
  overflow-wrap: anywhere;
}
.location-back {
  flex: none;
  width: 60rpx;
  min-height: 68rpx;
  margin: 0 0 0 -14rpx;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  color: var(--sn-green-deep);
}
.location-header .location-bar {
  flex: 0 1 auto;
  min-width: 0;
  max-width: 54%;
  min-height: 64rpx;
  padding: 8rpx 20rpx;
  gap: 20rpx;
  border: 1px solid var(--sn-line);
  border-radius: 999rpx;
  background: transparent;
}
.location-header .location-main { gap: 5rpx; }
.location-header .location-icon { flex: none; width: 30rpx; height: 30rpx; }
.location-header .location-title { font-size: 24rpx; }
</style>
