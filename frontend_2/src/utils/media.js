import config from "../config.js"

export function resolveMediaUrl(value) {
  const url = String(value || "").trim()
  if (!url || /^(https?:)?\/\//i.test(url) || url.startsWith("data:")) return url
  if (url.startsWith("/")) {
    return `${config.apiBase.replace(/\/api\/v1\/?$/, "")}${url}`
  }
  return `${config.mediaBase.replace(/\/$/, "")}/${url.replace(/^\/+/, "")}`
}