import { useState } from 'react'

import type { SocketFactory } from '../../api/rawFeed'
import type { FrameLog } from '../../lib/frameLog'
import { Drawer, DrawerTabs } from '../Drawer/Drawer'
import { BrokerTicks } from './BrokerTicks'
import { SentFrames } from './SentFrames'
import { Storage, type StorageApi } from './Storage'

type Tab = 'ticks' | 'frames'

const TABS: { id: Tab; label: string }[] = [
  { id: 'ticks', label: 'Broker ticks' },
  { id: 'frames', label: 'Sent to browser' },
]

interface Props {
  onClose: () => void
  storage?: StorageApi
  socketFactory?: SocketFactory
  log?: FrameLog
}

/**
 * What is stored, and the data as it streams (enhancement 56): every broker tick, and what
 * the page was sent. The Broker ticks socket is open only while that tab shows.
 */
export function DataDrawer({ onClose, storage, socketFactory, log }: Props) {
  const [tab, setTab] = useState<Tab>('ticks')
  return (
    <Drawer name="Data" subtitle="what is stored, and the feeds as they arrive" onClose={onClose}>
      <Storage api={storage} />
      <DrawerTabs tabs={TABS} active={tab} onSelect={setTab} />
      {tab === 'ticks' ? <BrokerTicks socketFactory={socketFactory} /> : <SentFrames log={log} />}
    </Drawer>
  )
}
