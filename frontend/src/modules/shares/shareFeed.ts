import { useEffect } from 'react'

import { OwnSocket, type SocketFactory } from '../../core/api/ownSocket'
import { clientLatency } from '../../core/lib/latency'
import { useSharesStore } from './store'
import type { ShareFrame } from './types'

/**
 * The open share's socket, `/ws/share/{symbol}`, for as long as the caller is on the page:
 * its price, book and minutes at every move, where the main socket sends the list once a
 * second. Another share closes it and opens its own.
 */
export function useShareFeed(symbol: string | null, factory?: SocketFactory): void {
  useEffect(() => {
    if (symbol === null) return
    const { beginShare, applyDetail, applyDay, setUnavailable } = useSharesStore.getState()
    beginShare(symbol)
    const socket = new OwnSocket<ShareFrame>(
      `/ws/share/${encodeURIComponent(symbol)}`,
      {
        onFrame: (f, recvAt) => {
          if (f.type === 'share_day') {
            applyDay(f.payload)
            return
          }
          if (f.lat) clientLatency.recordFrame(f.t_out, recvAt, f.lat)
          applyDetail(f.payload)
        },
        onUnavailable: setUnavailable,
        onState: () => undefined,
      },
      factory,
    )
    socket.start()
    return () => {
      socket.stop()
      beginShare(null)
    }
  }, [symbol, factory])
}
