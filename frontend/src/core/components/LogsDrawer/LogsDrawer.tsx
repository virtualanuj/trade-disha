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
  /** the app's packages, in order: `core`, its markets, its connectors (the package filter) */
  packages?: readonly string[]
}

/**
 * What went wrong, readably (enhancement 60): the server's log file (warnings, errors and
 * their tracebacks) and the feed's events (gaps, logouts, restarts), each read when its
 * tab shows and on ↻. "All apps" (E77.9c) is held here, so it holds across the tabs; it
 * is off each time the drawer opens.
 */
export function LogsDrawer({ onClose, api, packages }: Props) {
  const [tab, setTab] = useState<Tab>('app')
  const [allApps, setAllApps] = useState(false)
  return (
    <Drawer
      name="Logs"
      subtitle="the app's log, and the feed's gaps and restarts"
      onClose={onClose}
    >
      <DrawerTabs tabs={TABS} active={tab} onSelect={setTab} />
      {tab === 'app' ? (
        <AppLog api={api} packages={packages} allApps={allApps} onAllApps={setAllApps} />
      ) : (
        <FeedEvents api={api} allApps={allApps} onAllApps={setAllApps} />
      )}
    </Drawer>
  )
}
