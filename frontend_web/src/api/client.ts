export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public requestId: string,
    public status: number,
  ) {
    super(message)
    this.name = "ApiError"
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"
  body?: unknown
  token?: string
  fetcher?: typeof fetch
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "")
const operatorMessages: Record<string, string> = {
  ASSIGNMENT_CONFLICT: "当前没有可绑定的房间，请刷新房态并按规则处理",
  SELECTED_ROOM_UNAVAILABLE: "所选房间已不可用或存在时段冲突，请刷新后重新选房",
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const fetcher = options.fetcher ?? fetch
  const isFormData = options.body instanceof FormData
  const requestBody: BodyInit | undefined = options.body instanceof FormData
    ? options.body
    : options.body === undefined ? undefined : JSON.stringify(options.body)
  const response = await fetcher(`${baseUrl}${path}`, {
    method: options.method ?? "GET",
    headers: {
      // FormData 必须让浏览器自动生成带 boundary 的 Content-Type。
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}),
    },
    body: requestBody,
  })
  const body = await response.json().catch(() => ({})) as Record<string, unknown>
  if (!response.ok) {
    const code = String(body.code ?? "HTTP_ERROR")
    throw new ApiError(
      code, operatorMessages[code] ?? String(body.message ?? `请求失败（${response.status}）`),
      String(body.request_id ?? response.headers.get("X-Request-ID") ?? "unknown"), response.status,
    )
  }
  return body as T
}
