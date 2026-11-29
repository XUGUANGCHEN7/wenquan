export function moveMenuItem<T extends { id: string }>(items: readonly T[], id: string, target: number): T[] {
  const result = [...items]
  const source = result.findIndex(item => item.id === id)
  if (source < 0 || !Number.isInteger(target) || target < 0 || target >= result.length) return result
  const [item] = result.splice(source, 1)
  result.splice(target, 0, item!)
  return result
}
