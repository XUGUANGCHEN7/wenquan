import { computed, reactive } from "vue"
import { parseRoomCode } from "./room-code"

const LOCATION_KEY = "dining_location"
const PUBLIC_LABEL = "公共餐厅 · 到店取餐"

const state = reactive({
  scene: "PRIVATE_ROOM",
  roomCode: "",
  roomNumber: "",
  canOrder: false,
  message: "",
  publicLabel: PUBLIC_LABEL,
  ready: false,
})

export const diningLocation = state

export const isPublicRestaurant = computed(() => state.scene === "PUBLIC_RESTAURANT")

export const locationTitle = computed(() => {
  if (state.scene === "PUBLIC_RESTAURANT") return state.publicLabel
  return state.roomNumber ? `私汤房 · ${state.roomNumber}` : "请选择送餐房间"
})

export const locationHint = computed(() => {
  if (state.scene === "PUBLIC_RESTAURANT") return "大厅点餐 · 到店"
  if (state.canOrder) return "房间可下单"
  return state.message || "当前房间暂不可下单"
})

export function loadLocation() {
  if (state.ready) return state
  const stored = uni.getStorageSync(LOCATION_KEY)
  if (stored && typeof stored === "object" && stored.scene) {
    Object.assign(state, {
      scene: stored.scene === "PUBLIC_RESTAURANT" ? "PUBLIC_RESTAURANT" : "PRIVATE_ROOM",
      roomCode: stored.roomCode || "",
      roomNumber: stored.roomNumber || "",
      canOrder: Boolean(stored.canOrder),
      message: stored.message || "",
      publicLabel: stored.publicLabel || PUBLIC_LABEL,
    })
  } else {
    state.roomCode = parseRoomCode({})
  }
  state.ready = true
  return state
}

export function setPrivateRoom({ roomCode, roomNumber, canOrder, message }) {
  Object.assign(state, {
    scene: "PRIVATE_ROOM",
    roomCode: roomCode || state.roomCode,
    roomNumber: String(roomNumber || ""),
    canOrder: Boolean(canOrder),
    message: message || "",
    ready: true,
  })
  persistLocation()
}

export function setPublicRestaurant(label = PUBLIC_LABEL) {
  Object.assign(state, {
    scene: "PUBLIC_RESTAURANT",
    roomCode: "",
    roomNumber: "",
    canOrder: true,
    message: "",
    publicLabel: label,
    ready: true,
  })
  persistLocation()
}

export function persistLocation() {
  uni.setStorageSync(LOCATION_KEY, {
    scene: state.scene,
    roomCode: state.roomCode,
    roomNumber: state.roomNumber,
    canOrder: state.canOrder,
    message: state.message,
    publicLabel: state.publicLabel,
  })
}
