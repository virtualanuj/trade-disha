/** a plain JSON object, as a frame carries it */
function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

/**
 * `next`, with every part that equals `prev`'s part being `prev`'s own object (spec §13.4).
 * A frame resends a whole chain or snapshot as new objects; kept this way, a row that did
 * not move is the same object as before and its memoised component is not drawn again.
 * Both are JSON values (objects, arrays, numbers, strings, booleans, null); arrays are
 * matched by position.
 */
export function keepSame<T>(prev: unknown, next: T): T {
  if (Object.is(prev, next)) return next
  if (Array.isArray(next)) {
    if (!Array.isArray(prev)) return next
    const before: unknown[] = prev
    let same = before.length === next.length
    const out = next.map((v: unknown, i) => {
      const kept = keepSame(before[i], v)
      if (kept !== before[i]) same = false
      return kept
    })
    return (same ? prev : out) as T
  }
  if (!isRecord(next) || !isRecord(prev)) return next
  const keys = Object.keys(next)
  let same = keys.length === Object.keys(prev).length
  const out: Record<string, unknown> = {}
  for (const k of keys) {
    out[k] = keepSame(prev[k], next[k])
    if (out[k] !== prev[k] || !(k in prev)) same = false
  }
  return (same ? prev : out) as T
}

/** Whether two JSON values are the same all the way down: a memoised row's test for a value
 * worked out anew at each drawing. */
export function sameValue(a: unknown, b: unknown): boolean {
  return keepSame(a, b) === a
}

/**
 * `map` with `value` under `key`, kept as it was where it did not change: the same `map`
 * when nothing in the value moved, so a store's write of it wakes nobody.
 */
export function keptIn<T>(map: Record<string, T>, key: string, value: T): Record<string, T> {
  const kept = keepSame(map[key], value)
  return kept === map[key] && key in map ? map : { ...map, [key]: kept }
}
