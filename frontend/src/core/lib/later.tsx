import { lazy, useState, type ComponentType } from 'react'

/** fetches the component: `() => import('./Big').then((m) => m.Big)` */
type Load<P> = () => Promise<ComponentType<P>>

/** every part loaded later: what `loadLaterParts` fetches ahead of its first use */
const parts: (() => Promise<unknown>)[] = []

/**
 * A component in a file of its own, fetched when it is first shown or by `loadLaterParts`,
 * whichever comes first (spec §13.4). Once the file is here it is drawn at once, like any
 * other; before that it suspends, so it needs a `Suspense` above it. What was shown while the
 * file was still coming stays as it is, so nothing mounted is mounted again.
 */
export function later<P extends object>(load: Load<P>): ComponentType<P> {
  let got: ComponentType<P> | null = null
  let asked: ReturnType<Load<P>> | null = null
  const fetch = (): ReturnType<Load<P>> => {
    asked ??= load().then(
      (component) => {
        got = component
        return component
      },
      (e: unknown) => {
        asked = null // a file that did not come is asked for again at the next use
        throw e
      },
    )
    return asked
  }
  const Lazy = lazy(() => fetch().then((component) => ({ default: component })))
  parts.push(fetch)
  return function Later(props: P) {
    const [Shown] = useState<ComponentType<P>>(() => got ?? Lazy)
    return <Shown {...props} />
  }
}

/**
 * Fetches every part loaded later, once the page is up: by the time one is opened its file is
 * here and it shows at once. A file that does not come is left for its first use.
 */
export function loadLaterParts(): Promise<void> {
  return Promise.all(parts.map((fetch) => fetch().catch(() => undefined))).then(() => undefined)
}
