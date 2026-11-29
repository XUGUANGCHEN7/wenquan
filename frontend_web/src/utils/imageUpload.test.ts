import { describe, expect, it } from "vitest"
import { checkImageFile, mediaUrl, uploadImage } from "./imageUpload"

function imageFile(size: number, type = "image/jpeg"): File {
  return new File([new Uint8Array(size)], "a.jpg", { type })
}

describe("image upload helpers", () => {
  it("accepts only JPG/PNG files within the size limit", () => {
    expect(checkImageFile(imageFile(16))).toBe("")
    expect(checkImageFile(imageFile(16, "image/png"))).toBe("")
    expect(checkImageFile(imageFile(16, "image/webp"))).toBe("仅支持 JPG 或 PNG 图片")
    expect(checkImageFile(imageFile(2 * 1024 * 1024 + 1))).toBe("图片不能超过 2MB")
  })

  it("resolves backend-relative media paths against the API origin", () => {
    expect(mediaUrl("")).toBe("")
    expect(mediaUrl("https://cdn.example.test/a.jpg")).toBe("https://cdn.example.test/a.jpg")
    expect(mediaUrl("/media/uploads/img-1.jpg")).toMatch(/\/media\/uploads\/img-1\.jpg$/)
  })

  it("uploads through the injected post and returns the stored url", async () => {
    let receivedPath = ""
    let receivedBody: FormData | undefined
    const url = await uploadImage(imageFile(24), async (path, body) => {
      receivedPath = path
      receivedBody = body
      return { url: "/media/uploads/img-1.jpg" }
    })
    expect(url).toBe("/media/uploads/img-1.jpg")
    expect(receivedPath).toBe("/admin/media")
    expect(receivedBody?.get("file")).toBeInstanceOf(File)
  })
})
