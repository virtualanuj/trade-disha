import { useSyncExternalStore } from 'react'
import type { StoreApi } from 'zustand'

/**
 * One value read out of a module's own store (E77.9), with its type kept and the store's
 * hidden: what core reads of whichever module is in focus, through `useReader`.
 * `get` must return the same value while nothing it reads has changed (a slice, a number).
 */
export interface Reader<T> {
  subscribe: (onChange: () => void) => () => void
  get: () => T
}

/** a reader of `select` over `store` */
export function reader<S, T>(store: StoreApi<S>, select: (s: S) => T): Reader<T> {
  return {
    subscribe: (onChange) => store.subscribe(onChange),
    get: () => select(store.getState()),
  }
}

/** a reader that always gives `value`: for no module at all */
export function constant<T>(value: T): Reader<T> {
  return { subscribe: () => () => undefined, get: () => value }
}

/**
 * The reader's value, re-rendering when it changes. The reader may change between renders
 * (the focus moves to another module): the new one is subscribed to in place of the old.
 */
export function useReader<T>(r: Reader<T>): T {
  return useSyncExternalStore(r.subscribe, r.get)
}
