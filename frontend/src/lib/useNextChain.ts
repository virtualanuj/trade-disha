import { useEffect, useState } from 'react'

import { NextChainSocket, type SocketFactory } from '../api/nextChainFeed'
import type { ChainOut } from '../api/nseTypes'

export interface NextChainView {
  /** the next expiry's chain, once its socket has sent it */
  chain: ChainOut | null
  /** why the server cannot show it; null: it can (or has not said yet) */
  unavailable: string | null
}

const NONE: NextChainView = { chain: null, unavailable: null }

/**
 * The next expiry's chain of `index` (E68), from a socket open only while `on`: turning it
 * off, changing the index or unmounting closes the socket, and the server drops the
 * strikes once no page has it open.
 */
export function useNextChain(index: string, on: boolean, factory?: SocketFactory): NextChainView {
  const [view, setView] = useState<NextChainView & { key: string }>({ ...NONE, key: '' })
  const key = on ? index : ''
  useEffect(() => {
    if (!on) return
    const socket = new NextChainSocket(
      index,
      {
        onChain: (chain) => {
          setView({ chain, unavailable: null, key: index })
        },
        onUnavailable: (reason) => {
          setView({ chain: null, unavailable: reason, key: index })
        },
        onState: () => undefined,
      },
      factory,
    )
    socket.start()
    return () => {
      socket.stop()
      // a later Next waits for its own socket's chain, not this one's last
      setView({ ...NONE, key: '' })
    }
  }, [index, on, factory])
  // what an earlier socket (another index, or before switching back) sent is not shown
  return view.key === key && on ? view : NONE
}
