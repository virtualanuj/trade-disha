import { useState } from 'react'

import type { SocketFactory } from '../../api/rawFeed'
import type { FrameLog } from '../../lib/frameLog'
import { DrawerTabs } from '../Drawer/Drawer'
import { BrokerTicks } from './BrokerTicks'
import { SentFrames } from './SentFrames'

type Tab = 'ticks' | 'frames'

const TABS: { id: Tab; label: string }[] = [
  { id: 'ticks', label: 'Broker ticks' },
  { id: 'frames', label: 'Sent to browser' },
]

export interface LiveFeedsViewProps {
  socketFactory?: SocketFactory | undefined
  log?: FrameLog | undefined
}

/**
 * The data as it streams: every broker tick, and what this page was sent. Shown in the Live
 * Feeds drawer and on its page (`#feeds`); it fills the column it is put in. The Broker ticks socket is open only while that tab shows.
 */
export function LiveFeedsView({ socketFactory, log }: LiveFeedsViewProps) {
  const [tab, setTab] = useState<Tab>('ticks')
  return (
    <>
      <DrawerTabs tabs={TABS} active={tab} onSelect={setTab} />
      {tab === 'ticks' ? <BrokerTicks socketFactory={socketFactory} /> : <SentFrames log={log} />}
    </>
  )
}
