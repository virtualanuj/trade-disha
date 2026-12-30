import { useCallback, useEffect, useState } from 'react'

import { fetchPastChain, fetchPastExpiries, loadPastChain } from './api'
import type { ChainOut, PastExpiryOut } from './types'

const NO_EXPIRIES: PastExpiryOut[] = []

/**
 * The expiries before `current`, the newest first; asked for again when the current one or the
 * index changes. None while they are not known, or cannot be had: the drop-down then offers
 * the current and the next as ever.
 */
export function usePastExpiries(index: string, current: string | undefined): PastExpiryOut[] {
  const [known, setKnown] = useState({ key: '', expiries: NO_EXPIRIES })
  const key = current === undefined ? '' : `${index} ${current}`
  useEffect(() => {
    if (current === undefined) return
    const ctl = new AbortController()
    fetchPastExpiries(index, ctl.signal).then(
      (expiries) => {
        if (!ctl.signal.aborted) setKnown({ key: `${index} ${current}`, expiries })
      },
      () => undefined,
    )
    return () => {
      ctl.abort()
    }
  }, [index, current])
  return known.key === key ? known.expiries : NO_EXPIRIES
}

export interface PastChainView {
  chain: ChainOut | null
  /** why there is no chain to show; null: there is one, or it is on its way */
  problem: string | null
  /** try again after a fetch that failed; null: nothing failed, or trying again is no use */
  retry: (() => void) | null
}

const LOADING: PastChainView = { chain: null, problem: null, retry: null }

/**
 * The closing chain of a past expiry; null: none is chosen. The server's stored one is read,
 * and one it lacks is fetched by itself, once. An answer for an earlier choice is dropped.
 */
export function usePastChain(index: string, expiry: string | null): PastChainView {
  const [attempt, setAttempt] = useState(0)
  const [got, setGot] = useState<{ key: string; chain: ChainOut | null; problem: string | null }>({
    key: '',
    chain: null,
    problem: null,
  })
  const [failed, setFailed] = useState('')
  const key = `${index} ${expiry ?? ''} ${String(attempt)}`
  useEffect(() => {
    if (expiry === null) return
    const ctl = new AbortController()
    const dropped = () => ctl.signal.aborted
    const load = async () => {
      let answer = await fetchPastChain(index, expiry, ctl.signal)
      if (dropped()) return
      if (answer.chain === null && answer.blocked === null) {
        answer = await loadPastChain(index, expiry)
      }
      if (!dropped()) setGot({ key, chain: answer.chain, problem: answer.blocked })
    }
    load().catch((e: unknown) => {
      if (dropped()) return
      setGot({ key, chain: null, problem: e instanceof Error ? e.message : String(e) })
      setFailed(key)
    })
    return () => {
      ctl.abort()
    }
  }, [index, expiry, key])
  const retry = useCallback(() => {
    setAttempt((n) => n + 1)
  }, [])
  if (expiry === null || got.key !== key) return LOADING
  return { chain: got.chain, problem: got.problem, retry: failed === key ? retry : null }
}
