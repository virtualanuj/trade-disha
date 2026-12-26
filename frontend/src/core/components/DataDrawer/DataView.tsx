import { useState } from 'react'

import type { SocketFactory } from '../../api/rawFeed'
import type { FrameLog } from '../../lib/frameLog'
import { DrawerTabs } from '../Drawer/Drawer'
import { BrokerTicks } from './BrokerTicks'
import { SentFrames } from './SentFrames'
import { Storage, type StorageApi } from './Storage'

type Tab = 'ticks' | 'frames'

const TABS: { id: Tab; label: string }[] = [
  { id: 'ticks', label: 'Broker ticks' },
  { id: 'frames', label: 'Sent to browser' },
]

export interface DataViewProps {
  storage?: StorageApi | undefined
  socketFactory?: SocketFactory | undefined
  log?: FrameLog | undefined
}

/**
 * What is stored, and the data as it streams: every broker tick, and what this page was
 * sent. Shown in the Data drawer and on the Data page (`#data`); it fills the column it is
 * put in. The Broker ticks socket is open only while that tab shows.
 */
export function DataView({ storage, socketFactory, log }: DataViewProps) {
  const [tab, setTab] = useState<Tab>('ticks')
  return (
    <>
      <Storage api={storage} />
      <DrawerTabs tabs={TABS} active={tab} onSelect={setTab} />
      {tab === 'ticks' ? <BrokerTicks socketFactory={socketFactory} /> : <SentFrames log={log} />}
    </>
  )
}
