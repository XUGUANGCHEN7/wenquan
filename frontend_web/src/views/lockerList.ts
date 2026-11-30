import { computed, reactive, watch, type Ref } from "vue"

interface LockerRow { id: string; number: string; zone: string; status: string }
const collator = new Intl.Collator("zh-CN", { numeric: true })

export function createLockerList<T extends LockerRow>(source: () => readonly T[], zone: Ref<string>) {
  const state = reactive({ query: "", status: "ALL", page: 1, pageSize: 20 })
  const filtered = computed(() => {
    const query = state.query.trim().toUpperCase().replace(/[\s号柜]/g, "")
    const numberQuery = /^(M|F)?(\d+)$/.exec(query)
    return source().filter(row => {
      if (row.zone !== zone.value) return false
      if (state.status !== "ALL" && !(state.status === "IN_USE" ? ["IN_USE", "BOUND"].includes(row.status) : row.status === state.status)) return false
      if (!query) return true
      if (numberQuery) {
        const number = /^(M|F)?(\d+)$/.exec(row.number.toUpperCase())
        return !!number && (!numberQuery[1] || number[1] === numberQuery[1]) && Number(number[2]) === Number(numberQuery[2])
      }
      return row.number.toUpperCase().includes(query)
    }).sort((a, b) => collator.compare(a.number, b.number) || a.id.localeCompare(b.id))
  })
  const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / state.pageSize)))
  const currentPage = computed(() => Math.min(pageCount.value, Math.max(1, Math.trunc(Number(state.page)) || 1)))
  const visible = computed(() => filtered.value.slice((currentPage.value - 1) * state.pageSize, currentPage.value * state.pageSize))
  const stopFilters = watch(() => [zone.value, state.query, state.status, state.pageSize], () => { state.page = 1 }, { flush: "sync" })
  const stopPages = watch(pageCount, () => { state.page = currentPage.value }, { flush: "sync" })
  function clear() { state.query = ""; state.status = "ALL"; state.page = 1 }
  function dispose() { stopFilters(); stopPages() }
  return { state, filtered, visible, currentPage, pageCount, clear, dispose }
}
