import { useEffect, useState } from 'react'

interface Answer<T> {
  /** the question it answers */
  ask: Ask<T>
  revision: number
  data: T | null
  error: string | null
}

export type Ask<T> = (signal: AbortSignal) => Promise<T>

export interface Load<T> {
  /** the last answer, kept while the next is on its way; null after one that failed */
  data: T | null
  error: string | null
  /** the answer to this question is not in yet */
  loading: boolean
}

/** Asks when the question changes (keep `ask` stable) and at each new `revision`; no
 * question (`null`) has no answer. */
export function useLoad<T>(ask: Ask<T> | null, revision: number): Load<T> {
  const [answer, setAnswer] = useState<Answer<T> | null>(null)
  useEffect(() => {
    if (ask === null) return
    const ctl = new AbortController()
    ask(ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setAnswer({ ask, revision, data, error: null })
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return
        const error = e instanceof Error ? e.message : 'failed'
        setAnswer({ ask, revision, data: null, error })
      })
    return () => {
      ctl.abort()
    }
  }, [ask, revision])
  if (ask === null) return { data: null, error: null, loading: false }
  return {
    data: answer?.data ?? null,
    error: answer?.error ?? null,
    loading: answer?.ask !== ask || answer.revision !== revision,
  }
}
