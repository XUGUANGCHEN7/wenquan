import { resolveMediaUrl } from "./media.js"

const DEFAULT_COVER = "/static/images/dining-placeholder.png"

export function menuImage(item) {
  return resolveMediaUrl(item?.image_url) || DEFAULT_COVER
}

export function merchantCover(merchant, items = []) {
  const storefront = resolveMediaUrl(merchant?.image_url)
  if (storefront) return storefront
  const firstItemWithImage = items.find((item) => item.merchant_id === merchant?.id && item.image_url?.trim())
  return menuImage(firstItemWithImage)
}

export function merchantCategories(merchant, items = []) {
  return [...new Set(items
    .filter((item) => item.merchant_id === merchant?.id)
    .map((item) => item.category)
    .filter(Boolean))]
}

export function merchantDescription(merchant, items = []) {
  if (typeof merchant?.description === "string" && merchant.description.trim()) return merchant.description.trim()
  const categories = merchantCategories(merchant, items)
  return categories.length ? categories.slice(0, 2).join(" · ") : "现点现做 · 以商家接单为准"
}
