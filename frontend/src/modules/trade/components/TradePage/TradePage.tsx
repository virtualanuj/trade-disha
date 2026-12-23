import type { ComponentType } from 'react'

import { AnalyticsIcon, BankIcon, TradesIcon } from '../../../../core/components/Icons/Icons'
import type { PageProps } from '../../../../core/lib/modules'
import { useHash } from '../../../../core/lib/view'
import { ANALYTICS_HASH, ANALYTICS_LABEL, BANK_HASHES, BANK_LABEL } from '../../lib/views'
import {
  LiveBank,
  LiveBankStatement,
  LiveTradeAnalytics,
  LiveTradeLog,
} from '../TradeLive/TradeLive'

/**
 * The Trade page (E81): the paper bank on top, then the trades, their analytics or the bank's
 * statement. Each view has its own hash (#trades, #analytics, #bank), so a reload, the back
 * button and a link keep it.
 */
export function TradePage(props: PageProps) {
  const hash = useHash()
  const onBank = BANK_HASHES.includes(hash)
  const onAnalytics = hash === ANALYTICS_HASH
  return (
    <div className="flex min-w-0 flex-1 flex-col text-xs" data-testid="trade-page">
      <div className="flex flex-col gap-2 px-4 pt-4">
        <div className="rounded border border-border bg-bg-elev p-3">
          <LiveBank />
        </div>
        <nav className="flex border-b border-border" aria-label="Trades and bank">
          <ViewLink
            href="#trades"
            label="Trades"
            Icon={TradesIcon}
            active={!onBank && !onAnalytics}
          />
          <ViewLink
            href={`#${ANALYTICS_HASH}`}
            label={ANALYTICS_LABEL}
            Icon={AnalyticsIcon}
            active={onAnalytics}
          />
          <ViewLink href="#bank" label={BANK_LABEL} Icon={BankIcon} active={onBank} />
        </nav>
      </div>
      {onBank ? (
        <LiveBankStatement {...props} />
      ) : onAnalytics ? (
        <LiveTradeAnalytics {...props} />
      ) : (
        <LiveTradeLog {...props} />
      )}
    </div>
  )
}

function ViewLink({
  href,
  label,
  Icon,
  active,
}: {
  href: string
  label: string
  Icon: ComponentType
  active: boolean
}) {
  return (
    <a
      href={href}
      aria-current={active ? 'page' : undefined}
      className={`-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-1.5 text-sm font-medium ${
        active ? 'border-accent text-fg' : 'border-transparent text-fg-muted hover:text-fg'
      }`}
    >
      <Icon />
      {label}
    </a>
  )
}
