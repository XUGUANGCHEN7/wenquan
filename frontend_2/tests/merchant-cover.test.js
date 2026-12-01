import test from "node:test"
import assert from "node:assert/strict"
import { merchantCover, menuImage } from "../src/utils/presentation.js"
import { resolveMediaUrl } from "../src/utils/media.js"

test("merchant cover prefers storefront image, then first item image, then fallback", () => {
  assert.equal(
    merchantCover(
      { id: "m1", image_url: "menu/storefront.jpg" },
      [{ merchant_id: "m1", image_url: "menu/dish.jpg" }],
    ),
    resolveMediaUrl("menu/storefront.jpg"),
  )
  assert.equal(
    merchantCover({ id: "m1", image_url: "" }, [
      { merchant_id: "other", image_url: "menu/other.jpg" },
      { merchant_id: "m1", image_url: " " },
      { merchant_id: "m1", image_url: "menu/dish.jpg" },
    ]),
    resolveMediaUrl("menu/dish.jpg"),
  )
  assert.equal(merchantCover({ id: "m1" }, []), "/static/images/dining-placeholder.png")
  assert.equal(menuImage({ id: "menu-noodles" }), "/static/images/dining-placeholder.png")
})
