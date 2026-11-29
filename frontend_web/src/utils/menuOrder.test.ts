import { describe, it, expect } from "vitest"
import { moveMenuItem } from "./menuOrder"

describe("menu order", () => {
  const items = [{ id: "a" }, { id: "b" }, { id: "c" }]
  it("moves a row up, down or across the list without modifying the source", () => {
    expect(moveMenuItem(items, "c", 0).map(row => row.id)).toEqual(["c", "a", "b"])
    expect(moveMenuItem(items, "a", 2).map(row => row.id)).toEqual(["b", "c", "a"])
    expect(moveMenuItem(items, "b", 0).map(row => row.id)).toEqual(["b", "a", "c"])
    expect(items.map(row => row.id)).toEqual(["a", "b", "c"])
  })
  it("keeps the order when a target is out of range or a dragged row no longer exists", () => {
    for (const target of [-1, 3, 1.5]) expect(moveMenuItem(items, "a", target)).toEqual(items)
    expect(moveMenuItem(items, "gone", 1)).toEqual(items)
    expect(moveMenuItem([], "a", 0)).toEqual([])
  })
})
