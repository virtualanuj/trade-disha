import { OwnSocket, type OwnSocketHandlers, type SocketFactory } from '../../core/api/ownSocket'
import type { ChainOut, NextChainFrame } from './types'

export type { SocketFactory }

export interface NextChainHandlers extends Pick<
  OwnSocketHandlers<never>,
  'onUnavailable' | 'onState'
> {
  onChain: (chain: ChainOut) => void
}

type ChainFrame = Extract<NextChainFrame, { type: 'chain' }>

/**
 * The next expiry's option chain, `/ws/next-chain/{index}`. Open only while the Option
 * chain panel shows the next expiry: the server keeps its strikes on the feed while some
 * page has it open. It cannot be shown for good in a replay or for an unknown index.
 */
export class NextChainSocket extends OwnSocket<ChainFrame> {
  constructor(
    index: string,
    { onChain, onUnavailable, onState }: NextChainHandlers,
    factory?: SocketFactory,
  ) {
    super(
      `/ws/next-chain/${encodeURIComponent(index)}`,
      {
        onFrame: (f) => {
          onChain(f.payload)
        },
        onUnavailable,
        onState,
      },
      factory,
    )
  }
}
