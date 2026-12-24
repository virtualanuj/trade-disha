import { useEffect, useRef, useState } from 'react'

/** `value` as it was at the last full second: for work that a price moving on every tick
 * would start too often. */
export function useEverySecond<T>(value: T): T {
  const latest = useRef(value)
  const [shown, setShown] = useState(value)
  useEffect(() => {
    latest.current = value
  }, [value])
  useEffect(() => {
    const id = setInterval(() => {
      setShown(latest.current)
    }, 1_000)
    return () => {
      clearInterval(id)
    }
  }, [])
  return shown
}
