const MAX_UPLOAD_BYTES = 2 * 1024 * 1024
const ALLOWED_TYPES = new Set(["image/jpeg", "image/png"])
const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1")
  .replace(/\/api\/v1\/?$/, "")

export interface MediaUploadResponse {
  url: string
}

/** 上传前预检：返回空串表示通过，否则返回给用户看的错误文案。 */
export function checkImageFile(file: File): string {
  if (!ALLOWED_TYPES.has(file.type)) return "仅支持 JPG 或 PNG 图片"
  if (file.size > MAX_UPLOAD_BYTES) return "图片不能超过 2MB"
  return ""
}

/** 后端相对路径（/media/...）拼上 API 同源域名；外链原样返回。 */
export function mediaUrl(path: string): string {
  if (!path) return ""
  if (/^https?:\/\//i.test(path)) return path
  return `${API_ORIGIN}${path.startsWith("/") ? "" : "/"}${path}`
}

/** 上传图片并返回可直接入库的 URL；post 由调用方注入便于测试。 */
export async function uploadImage(
  file: File,
  post: (path: string, body: FormData) => Promise<MediaUploadResponse>,
): Promise<string> {
  const body = new FormData()
  body.append("file", file)
  return (await post("/admin/media", body)).url
}
