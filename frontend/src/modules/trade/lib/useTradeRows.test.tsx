import { renderHook, waitFor } from '@testing-library/react'

import { useTradeStore } from '../store'
import { closedTrade, trade } from '../test/fixtures'
import type { PaperTradeOut } from '../types'
import { useTradeRows } from './useTradeRows'

const INITIAL = useTradeStore.getState()
const won = closedTrade('w', 300)
const lost = closedTrade('l', -100)

describe('the trades that pass the filters', () => {
  beforeEach(() => {
    useTradeStore.setState(INITIAL, true)
  })

  const show = async (latest: PaperTradeOut[]) => {
    const load = vi.fn().mockResolvedValue([trade, won, lost])
    const hook = renderHook(({ live }) => useTradeRows(load, 0, live), {
      initialProps: { live: latest },
    })
    await waitFor(() => {
      expect(hook.result.current.loaded).toBe(true)
    })
    return hook
  }

  it('are the same closed list while only an open trade’s price moves', async () => {
    const { result, rerender } = await show([trade])
    const before = result.current
    expect(before.closed.map((t) => t.id)).toEqual(['w', 'l'])
    rerender({ live: [{ ...trade, ltp: 120, live_net: 1175 }] })
    expect(result.current.open[0]?.ltp).toBe(120)
    expect(result.current.closed).toBe(before.closed) // what is summed from it need not be again
  })

  it('are a new closed list once a trade closes', async () => {
    const { result, rerender } = await show([trade])
    const before = result.current.closed
    rerender({ live: [closedTrade(trade.id, 590)] })
    expect(result.current.open).toEqual([])
    expect(result.current.closed).not.toBe(before)
    expect(result.current.closed.map((t) => t.id)).toEqual([trade.id, 'w', 'l'])
  })
})
