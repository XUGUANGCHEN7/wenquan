import config from "../config.js"

function valid(value) {
  return value && /^[A-Za-z0-9_-]{2,80}$/.test(value) ? value.toUpperCase() : null
}

export function parseRoomCode(options = {}, fallback = config.devRoomCode) {
  try {
    const scene = options.scene ? valid(decodeURIComponent(options.scene)) : null
    if (scene) return scene
    if (options.q) {
      const url = decodeURIComponent(options.q)
      const match = url.match(/[?&](?:scene|room)=([^&]+)/)
      const fromUrl = match && valid(decodeURIComponent(match[1]))
      if (fromUrl) return fromUrl
    }
  } catch {
    return fallback
  }
  return fallback
}
