import { useState } from 'react'

import { Drawer, DrawerTabs } from '../Drawer/Drawer'
import { AppLog, type AppLogApi } from './AppLog'
import { FeedEvents, type FeedEventsApi } from './FeedEvents'

export type LogsApi = AppLogApi & FeedEventsApi

type Tab = 'app' | 'feed'

const TABS: { id: Tab; label: string }[] = [
  { id: 'app', label: 'App log' },
  { id: 'feed', label: 'Feed events' },
]

interface Props {
  onClose: () => void
  api?: LogsApi
}

/**
 * What went wrong, readably (enhancement 60): the server's log file (warnings, errors and
 * their tracebacks) and the feed's events (gaps, logouts, restarts), each read when its
 * tab shows and on ↻.
 */
export function LogsDrawer({ onClose, api }: Props) {
  const [tab, setTab] = useState<Tab>('app')
  return (
    <Drawer
      name="Logs"
      subtitle="the app's log, and the feed's gaps and restarts"
      onClose={onClose}
    >
      <DrawerTabs tabs={TABS} active={tab} onSelect={setTab} />
      {tab === 'app' ? <AppLog api={api} /> : <FeedEvents api={api} />}
    </Drawer>
  )
}
