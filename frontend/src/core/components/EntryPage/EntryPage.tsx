import type { ReactNode } from 'react'

import { useTheme } from '../../theme/useTheme'

/** what every page says where other people use the app (E94) */
export const EDUCATION = 'For education only. Not investment advice.'

export const FIELD =
  'mt-1 w-full rounded border border-border bg-bg px-2 py-1.5 text-fg focus:border-accent focus:outline-none'
export const PRIMARY =
  'rounded bg-accent px-3 py-1.5 font-medium text-bg hover:opacity-90 disabled:opacity-50'

/** The frame of the screens before the app: sign-in, registration and the terms. */
export function EntryPage({
  title,
  wide = false,
  children,
}: {
  title: string
  /** for the terms, which are long */
  wide?: boolean
  children: ReactNode
}) {
  useTheme() // the page's colours, as the reader last chose them
  return (
    <main className="flex min-h-full items-start justify-center overflow-auto p-4 pt-[8vh] text-[13px] text-fg">
      <div
        className={`w-full rounded border border-border bg-bg-elev p-5 shadow-xl ${wide ? 'max-w-2xl' : 'max-w-sm'}`}
      >
        <p className="font-semibold tracking-wide">TradeDisha</p>
        <h1 className="mt-3 text-base font-semibold">{title}</h1>
        {children}
        <p className="mt-5 border-t border-border/60 pt-3 text-fg-muted">{EDUCATION}</p>
      </div>
    </main>
  )
}

/** a server's refusal, read out */
export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="mt-2 text-bear">
      {text}
    </p>
  ) : null
}

/** the six digits an authenticator app shows */
export function CodeField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="mt-3 block text-fg-muted">
      The 6-digit code from your authenticator app
      <input
        className={`${FIELD} text-center font-mono text-lg tracking-[0.3em]`}
        inputMode="numeric"
        autoComplete="one-time-code"
        value={value}
        onChange={(e) => {
          onChange(e.target.value.replace(/\D/g, '').slice(0, 6))
        }}
      />
    </label>
  )
}
