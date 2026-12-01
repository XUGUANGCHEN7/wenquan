import { computed, reactive } from "vue"
import { parseRoomCode } from "./room-code"
import { request } from "./api"

const LOCATION_KEY = "dining_location"
const PUBLIC_LABEL = "公共餐厅 · 到店取餐"
export const ROOM_ORDERING_HINT = "请选择使用中的私汤房或公共餐厅"
let selectionVersion = 0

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
  return state.message || ROOM_ORDERING_HINT
})

export function loadLocation() {
  if (state.ready) return state
  const stored = uni.getStorageSync(LOCATION_KEY)
  if (stored && typeof stored === "object" && stored.scene) {
    Object.assign(state, {
      scene: stored.scene === "PUBLIC_RESTAURANT" ? "PUBLIC_RESTAURANT" : "PRIVATE_ROOM",
      roomCode: stored.roomCode || "",
      roomNumber: stored.roomNumber || "",
      canOrder: stored.scene === "PUBLIC_RESTAURANT",
      publicLabel: stored.publicLabel || PUBLIC_LABEL,
    })
  } else {
    state.roomCode = parseRoomCode({})
  }
  state.ready = true
  return state
}

export function setPrivateRoom({ roomCode, roomNumber, canOrder, message }) {
  selectionVersion++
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
  selectionVersion++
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

export function requestRoomContext(roomCode) {
  return request(`/dining/room-context/${encodeURIComponent(roomCode)}`, { auth: false })
}

export async function refreshDiningLocation() {
  if (isPublicRestaurant.value) return true
  const code = state.roomCode
  if (!code) return false
  const selection = selectionVersion
  let context
  try {
    context = await requestRoomContext(code)
  } catch {
    context = { message: "房间状态读取失败，请重新选择位置" }
  }
  if (selection !== selectionVersion) return false
  Object.assign(state, {
    roomNumber: context?.room_number || state.roomNumber,
    canOrder: context?.can_order === true,
    message: context?.message || "",
  })
  persistLocation()
  return state.canOrder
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
