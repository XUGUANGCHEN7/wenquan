import { expect, it } from "vitest"
import { ref } from "vue"
import { createLockerList } from "./lockerList"

function fixture() {
  const rows = ref(Array.from({ length: 237 }, (_, i) => ({ id: `m${i+1}`, number: `M${String(i+1).padStart(3,"0")}`, zone: "MALE", status: i===199 ? "IN_USE" : "FREE" })).reverse())
  rows.value.push({id:"f200",number:"F200",zone:"FEMALE",status:"FREE"})
  const zone = ref("MALE")
  const model = createLockerList(() => rows.value, zone)
  return { rows, zone, ...model }
}

it("finds 200 or M200 directly within the selected zone", () => {
  const model = fixture()
  for (const query of ["200", " M200 ", "m0200", "200号柜"]) {
    model.state.query = query
    expect(model.visible.value.map(row=>row.id)).toEqual(["m200"])
  }
  model.zone.value = "FEMALE"; model.state.query = "200"
  expect(model.visible.value.map(row=>row.id)).toEqual(["f200"])
  model.dispose()
})

it("paginates in numeric order and supports page size and page jumps", () => {
  const model = fixture()
  expect(model.visible.value).toHaveLength(20)
  expect(model.visible.value[0].number).toBe("M001")
  model.state.page = 10
  expect(model.visible.value[0].number).toBe("M181")
  expect(model.visible.value[19].number).toBe("M200")
  model.state.pageSize = 50
  expect(model.currentPage.value).toBe(1)
  expect(model.visible.value).toHaveLength(50)
  model.state.page = 100
  expect(model.currentPage.value).toBe(5)
  expect(model.visible.value.at(-1)?.number).toBe("M237")
  model.dispose()
})

it("resets pages on filtering and clamps the page when an in-use locker is released", () => {
  const model = fixture()
  model.state.page = 10; model.state.status = "IN_USE"
  expect(model.currentPage.value).toBe(1)
  expect(model.visible.value.map(row=>row.id)).toEqual(["m200"])
  model.rows.value.find(row=>row.id==="m200")!.status="FREE"
  expect(model.visible.value).toEqual([])
  expect(model.pageCount.value).toBe(1)
  model.state.status="ALL"; model.state.page=10; model.state.query="missing"
  expect(model.visible.value).toEqual([])
  model.clear()
  expect(model.visible.value[0].number).toBe("M001")
  model.dispose()
})

it("keeps disabled lockers visible and filters them by status", () => {
  const model = fixture()
  model.rows.value.find(row => row.id === "m200")!.status = "DISABLED"
  model.state.status = "DISABLED"
  expect(model.visible.value.map(row => row.id)).toEqual(["m200"])
  model.state.status = "FREE"
  expect(model.filtered.value.some(row => row.id === "m200")).toBe(false)
  model.clear()
  expect(model.filtered.value.some(row => row.id === "m200")).toBe(true)
  model.dispose()
})
