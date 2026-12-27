import type { ComponentProps } from 'react'

import { StatusStrip, TopBar } from '../components/TopBar/TopBar'

/** what the page gives the bar, with what its status strip reads for itself there */
export type TopBarAtProps = Omit<ComponentProps<typeof TopBar>, 'status'> &
  ComponentProps<typeof StatusStrip>

/**
 * The top bar as the page draws it, for a test: its status strip at a given time and newest
 * tick, which on the page a live piece reads (`LiveTopBar`).
 */
export function TopBarAt({ ws, now, lastTickTs, pill, ...props }: TopBarAtProps) {
  const status = (
    <StatusStrip health={props.health} ws={ws} now={now} lastTickTs={lastTickTs} pill={pill} />
  )
  return <TopBar {...props} status={status} />
}
