import { describe, expect, it } from "vitest"
import { ApiError, request } from "./client"

describe("typed API client", () => {
  it("shows room conflicts without exposing internal turnover steps", async () => {
    for (const code of ["SELECTED_ROOM_UNAVAILABLE", "ASSIGNMENT_CONFLICT"]) {
      const fetcher: typeof fetch = async () => new Response(JSON.stringify({
        code, message: "没有可覆盖完整使用与清洁区间的房间", request_id: "room-conflict",
      }), { status: 409 })
      try {
        await request("/operations/rooms/verify-code", { fetcher })
        expect.fail("expected conflict")
      } catch (error) {
        expect(error).toBeInstanceOf(ApiError)
        expect((error as ApiError).code).toBe(code)
        expect((error as Error).message).not.toMatch(/清洁|cleaning/i)
        expect((error as Error).message).toMatch(/房间|分房/)
      }
    }
  })
  it("adds the current role token and decodes the stable error envelope", async () => {
    let authorization = ""
    const fetcher: typeof fetch = async (_url, init) => {
      authorization = String((init?.headers as Record<string, string>).Authorization)
      return new Response(JSON.stringify({ code: "RESOURCE_FORBIDDEN", message: "Denied", request_id: "req-web-1" }), {
        status: 403, headers: { "Content-Type": "application/json" },
      })
    }
    const call = request("/operations/wallet/member-demo", { token: "dev-finance", fetcher })
    await expect(call).rejects.toEqual(new ApiError("RESOURCE_FORBIDDEN", "Denied", "req-web-1", 403))
    expect(authorization).toBe("Bearer dev-finance")
  })

  it("returns parsed JSON for successful requests", async () => {
    const fetcher: typeof fetch = async () => new Response(JSON.stringify({ status: "ok" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    })
    await expect(request<{ status: string }>("/health", { fetcher })).resolves.toEqual({ status: "ok" })
  })

  it("passes FormData bodies through without forcing a JSON content type", async () => {
    let sentBody: FormData | string | undefined
    let contentType: string | undefined
    const form = new FormData()
    form.append("file", new File([new Uint8Array([1, 2, 3])], "a.jpg", { type: "image/jpeg" }))
    const fetcher: typeof fetch = async (_url, init) => {
      sentBody = init?.body as FormData | string | undefined
      contentType = (init?.headers as Record<string, string> | undefined)?.["Content-Type"]
      return new Response(JSON.stringify({ url: "/media/uploads/img-1.jpg" }), {
        status: 201, headers: { "Content-Type": "application/json" },
      })
    }
    await expect(request<{ url: string }>("/admin/media", { method: "POST", body: form, fetcher }))
      .resolves.toEqual({ url: "/media/uploads/img-1.jpg" })
    expect(sentBody).toBe(form)
    expect(contentType).toBeUndefined()
  })
})
