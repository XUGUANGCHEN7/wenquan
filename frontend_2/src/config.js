// 真机预览使用运行后端的电脑局域网 IP；模拟器自动使用本机回环地址。
const lanApiBase = "http://192.168.43.235:8000/api/v1"
const lanMediaBase = "http://192.168.43.235:8000/media"

function runningInDevtools() {
  try {
    if (typeof uni === "undefined") return false
    if (uni.getDeviceInfo) return uni.getDeviceInfo().platform === "devtools"
    return Boolean(uni.getSystemInfoSync) && uni.getSystemInfoSync().platform === "devtools"
  } catch (error) {
    return false
  }
}

function memberDevPreviewEnabled() {
  if (process.env.NODE_ENV !== "development") return false
  try {
    const version = uni.getAccountInfoSync()?.miniProgram?.envVersion
    if (version) return version === "develop"
  } catch {
    // 缺少有效 AppID 的模拟器可能无法读取账号信息。
  }
  return runningInDevtools()
}

export default {
  apiBase: runningInDevtools() ? "http://127.0.0.1:8000/api/v1" : lanApiBase,
  mediaBase: runningInDevtools() ? "http://127.0.0.1:8000/media" : lanMediaBase,
  development: true,
  memberDevPreview: memberDevPreviewEnabled(),
  devRoomCode: "ROOM-01",
}
