import { resolveMediaUrl } from "./media.js"

const DEFAULT_COVER = "/static/images/merchant-cover.png"
const MENU_FALLBACKS = {
  "menu-noodles": "/static/images/menu-noodles.png",
  "menu-beef-rice": "/static/images/menu-beef-rice.png",
  "menu-tea": "/static/images/menu-tea.png",
}

export function menuImage(item) {
  return resolveMediaUrl(item?.image_url) || MENU_FALLBACKS[item?.id] || DEFAULT_COVER
}

export function merchantCover(merchant, items = []) {
  const storefront = resolveMediaUrl(merchant?.image_url)
  if (storefront) return storefront
  const firstItem = items.find((item) => item.merchant_id === merchant?.id)
  return firstItem ? menuImage(firstItem) : DEFAULT_COVER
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

export function merchantMeta(merchant, items = []) {
  const count = items.filter((item) => item.merchant_id === merchant?.id).length
  return count ? `${count} 道菜品 · 商家接单后制作 · 免配送费` : "商家接单后制作 · 免配送费"
}
