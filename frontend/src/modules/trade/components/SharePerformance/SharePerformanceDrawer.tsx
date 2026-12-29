import { useEffect, useState } from 'react'

import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { isoDay } from '../../../../core/lib/format'
import { marketNow } from '../../../../core/lib/marketClock'
import { usePref } from '../../../../core/lib/usePref'
import { fetchSharePerformance } from '../../api'
import type { SharePerformanceOut } from '../../types'
import { RANGES, rangeStart, type PerformanceRange } from '../../lib/performance'
import { SharePerformance } from './SharePerformance'

const asRange = (v: unknown): PerformanceRange => RANGES.find((r) => r.id === v)?.id ?? '3M'

interface Got {
  range: PerformanceRange | null
  data: SharePerformanceOut | null
  failed: string | null
}

/** The Equity menu's Performance pane: asked for when it opens and when the days change. */
export function SharePerformanceDrawer({ onClose }: { onClose: () => void }) {
  const [range, setRange] = usePref('tradedisha.performanceRange', asRange)
  const [got, setGot] = useState<Got>({ range: null, data: null, failed: null })
  useEffect(() => {
    const ctl = new AbortController()
    fetchSharePerformance(rangeStart(range, isoDay(marketNow())), ctl.signal)
      .then((data) => {
        setGot({ range, data, failed: null })
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return
        const failed = e instanceof Error ? e.message : 'could not be fetched'
        setGot({ range, data: null, failed })
      })
    return () => {
      ctl.abort()
    }
  }, [range])
  const mine = got.range === range
  return (
    <Drawer
      name="Performance"
      subtitle="how the shares you keep have done"
      width="wide"
      onClose={onClose}
    >
      <SharePerformance
        data={mine ? got.data : null}
        failed={mine ? got.failed : null}
        range={range}
        onRange={setRange}
      />
    </Drawer>
  )
}
