import { useEffect, useState } from 'react'

import {
  fetchUsers,
  inviteUser,
  newUserLink,
  recordSharing,
  removeUser,
  removeUserPhone,
  setUserRole,
  withdrawSharing,
} from '../../api/client'
import type { ConsentIn, InviteOut, Role, SharingOut, UserOut, UsersOut } from '../../api/types'
import { fmtDate, fmtIstTime } from '../../lib/format'
import { joinLink } from '../../lib/session'
import { Drawer } from '../Drawer/Drawer'
import { FIELD, PRIMARY, Problem } from '../EntryPage/EntryPage'
import { LockSwitch } from '../LockSwitch/LockSwitch'

const when = (ms: number) => `${fmtDate(ms)} ${fmtIstTime(ms)}`
const BUTTON =
  'rounded border border-border px-2 py-0.5 whitespace-nowrap text-fg-muted hover:text-fg disabled:opacity-50'
const DANGER = `${BUTTON} hover:border-bear hover:text-bear`
const ROLES: Record<Role, string> = { viewer: 'Viewer', trader: 'Trader', admin: 'Owner' }

/** runs a change, shows its refusal, and takes the list it answers with */
type Run = (change: () => Promise<UsersOut | null>) => Promise<boolean>

/**
 * Admin → Users (enhancement 94): invite people, see who has registered and accepted which
 * terms, and end anyone's access. A link's address is shown once, for the owner to send
 * themselves. Where the prices are an exchange's, nobody can be invited until the owner has
 * recorded the consents they hold.
 */
export function UsersDrawer({ onClose }: { onClose: () => void }) {
  const [data, setData] = useState<UsersOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [link, setLink] = useState<(InviteOut & { name: string }) | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    fetchUsers(ctrl.signal).then(setData, (e: unknown) => {
      if (!ctrl.signal.aborted) setError(e instanceof Error ? e.message : String(e))
    })
    return () => {
      ctrl.abort()
    }
  }, [])

  const run: Run = async (change) => {
    setError(null)
    try {
      setData((await change()) ?? (await fetchUsers()))
      return true
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      return false
    }
  }
  const invite = (name: string, make: () => Promise<InviteOut>) =>
    run(async () => {
      setLink({ ...(await make()), name })
      return null
    })

  return (
    <Drawer name="Users" subtitle="who can sign in" onClose={onClose}>
      <div className="flex flex-col gap-4 overflow-y-auto p-4">
        <Problem text={error} />
        {data === null ? (
          error ? null : (
            <p className="text-fg-muted">Loading…</p>
          )
        ) : (
          <>
            {data.sharing.needed ? <Sharing sharing={data.sharing} run={run} /> : null}
            <InviteForm
              roles={data.roles}
              closed={data.sharing.closed_because !== null}
              onInvite={(who) => invite(who.name, () => inviteUser(who))}
            />
            {link ? <LinkBox link={link} /> : null}
            <table className="w-full text-left">
              <thead className="text-xs text-fg-muted">
                <tr>
                  <th className="py-1 font-normal">Person</th>
                  <th className="py-1 font-normal">Type</th>
                  <th className="py-1 font-normal">Last signed in</th>
                  <th className="py-1 font-normal">Terms accepted</th>
                  <th className="py-1 font-normal">Phones</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {data.users.map((u) => (
                  <Person
                    key={u.id}
                    user={u}
                    roles={data.roles}
                    run={run}
                    onLink={() => invite(u.name, () => newUserLink(u.id))}
                  />
                ))}
              </tbody>
            </table>
            <p className="text-fg-muted">
              A trader has their own paper trades and paper bank, which nobody else sees, you
              included. A viewer sees the prices and signals only. When a trader is removed or made
              a viewer, their open trades run to their own exits.
            </p>
            <p className="text-fg-muted">
              Up to {data.max_users} people besides you. Removing someone signs them out at once.
              Someone who has lost their phone needs a new link; then remove the old phone.
            </p>
          </>
        )}
        <LockSwitch
          off="The lock is off: Admin opens without a new code, once you are signed in."
          onError={setError}
        />
      </div>
    </Drawer>
  )
}

function InviteForm({
  roles,
  closed,
  onInvite,
}: {
  roles: Role[]
  closed: boolean
  onInvite: (who: { name: string; phone: string; role: Role }) => Promise<boolean>
}) {
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [role, setRole] = useState<Role>('viewer')
  const submit = async () => {
    if (!(await onInvite({ name: name.trim(), phone, role }))) return
    setName('')
    setPhone('')
  }
  return (
    <form
      aria-label="Invite"
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault()
        void submit()
      }}
    >
      <label className="text-fg-muted">
        Name
        <input
          className={FIELD}
          value={name}
          maxLength={40}
          onChange={(e) => {
            setName(e.target.value)
          }}
        />
      </label>
      <label className="text-fg-muted">
        Phone number
        <input
          className={FIELD}
          type="tel"
          value={phone}
          onChange={(e) => {
            setPhone(e.target.value)
          }}
        />
      </label>
      <div className="text-fg-muted">
        Type
        <RoleSelect label="Type" value={role} roles={roles} onChange={setRole} />
      </div>
      <button
        type="submit"
        className={PRIMARY}
        disabled={closed || name.trim() === '' || phone.trim() === ''}
      >
        Invite
      </button>
    </form>
  )
}

function RoleSelect({
  value,
  roles,
  onChange,
  label,
}: {
  value: Role
  roles: Role[]
  onChange: (r: Role) => void
  label: string
}) {
  return (
    <select
      className={FIELD}
      aria-label={label}
      value={value}
      onChange={(e) => {
        onChange(e.target.value as Role)
      }}
    >
      {(roles.includes(value) ? roles : [value, ...roles]).map((r) => (
        <option key={r} value={r}>
          {ROLES[r]}
        </option>
      ))}
    </select>
  )
}

function LinkBox({ link }: { link: InviteOut & { name: string } }) {
  const [copied, setCopied] = useState(false)
  const address = joinLink(link.token)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address)
      setCopied(true)
    } catch {
      setCopied(false) // it can still be selected and copied by hand
    }
  }
  return (
    <section
      aria-label={`Link for ${link.name}`}
      className="rounded border border-accent/60 bg-bg p-3"
    >
      <p className="text-fg">
        Send this link to {link.name} yourself, privately. Whoever opens it first can register as
        them. It works once, until {when(link.ends_at)}, and is not shown again.
      </p>
      <div className="mt-2 flex gap-2">
        <input
          readOnly
          aria-label="Invitation link"
          className={`${FIELD} mt-0 font-mono`}
          value={address}
          onFocus={(e) => {
            e.target.select()
          }}
        />
        <button type="button" className={BUTTON} onClick={() => void copy()}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
    </section>
  )
}

function Person({
  user,
  roles,
  run,
  onLink,
}: {
  user: UserOut
  roles: Role[]
  run: Run
  onLink: () => Promise<boolean>
}) {
  const owner = user.role === 'admin'
  return (
    <tr className="border-t border-border/60 align-top">
      <td className="py-1.5 text-fg">
        {user.name}
        <div className="font-mono text-xs text-fg-muted">{user.phone}</div>
      </td>
      <td className="py-1.5 pr-3">
        {owner || roles.length < 2 ? (
          ROLES[user.role]
        ) : (
          <RoleSelect
            label={`Type of ${user.name}`}
            value={user.role}
            roles={roles}
            onChange={(r) => void run(() => setUserRole(user.id, r))}
          />
        )}
      </td>
      <td className="py-1.5 font-mono text-fg-muted">
        {user.last_signed_in !== null
          ? when(user.last_signed_in)
          : user.link_ends_at !== null
            ? `invited, until ${when(user.link_ends_at)}`
            : 'the link has ended'}
      </td>
      <td className="py-1.5 font-mono text-fg-muted">
        {user.terms_accepted_at !== null
          ? `${when(user.terms_accepted_at)}, version ${user.terms_version ?? ''}`
          : owner
            ? 'not asked'
            : 'no'}
      </td>
      <td className="py-1.5">
        {user.phones.map((p) => (
          <div key={p.id} className="mb-1 flex items-center gap-2">
            <span className="font-mono text-fg-muted">added {fmtDate(p.added_at)}</span>
            {owner && user.phones.length === 1 ? null : (
              <Sure
                label={`Remove the phone of ${user.name} added ${fmtDate(p.added_at)}`}
                text="Remove"
                onSure={() => void run(() => removeUserPhone(user.id, p.id))}
              />
            )}
          </div>
        ))}
      </td>
      <td className="py-1.5">
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className={BUTTON}
            aria-label={`New link for ${user.name}`}
            onClick={() => void onLink()}
          >
            {user.registered ? 'Add a phone' : 'New link'}
          </button>
          {owner ? null : (
            <Sure
              label={`Remove ${user.name}`}
              text="Remove"
              onSure={() => void run(() => removeUser(user.id))}
            />
          )}
        </div>
      </td>
    </tr>
  )
}

/** a button that asks once more before it acts */
function Sure({ label, text, onSure }: { label: string; text: string; onSure: () => void }) {
  const [asked, setAsked] = useState(false)
  return (
    <button
      type="button"
      className={DANGER}
      aria-label={asked ? `Confirm: ${label}` : label}
      onBlur={() => {
        setAsked(false)
      }}
      onClick={() => {
        if (asked) onSure()
        setAsked(!asked)
      }}
    >
      {asked ? 'Confirm?' : text}
    </button>
  )
}

const NONE: ConsentIn = { given_by: '', given_on: '', reference: '' }
const whole = (c: ConsentIn) => Boolean(c.given_by.trim() && c.given_on && c.reference.trim())

/** The consents to show exchange data to others: what the owner recorded, or the form. */
function Sharing({ sharing, run }: { sharing: SharingOut; run: Run }) {
  const [market, setMarket] = useState(NONE)
  const [sebi, setSebi] = useState(NONE)
  const { market_data: heldMarket, sebi: heldSebi } = sharing
  return (
    <section aria-label="Consent to share" className="rounded border border-warn/60 bg-warn/10 p-3">
      <p className="text-fg">
        {sharing.closed_because
          ? `Only you can use this app for now. ${sharing.closed_because}`
          : 'Others can use this app, on the consents you recorded.'}
      </p>
      {heldMarket && heldSebi ? (
        <>
          <p className="mt-2 text-fg-muted">
            Market data: {heldMarket.given_by}, {isoToDmy(heldMarket.given_on)},{' '}
            {heldMarket.reference}
          </p>
          <p className="text-fg-muted">
            SEBI&apos;s rules: {heldSebi.given_by}, {isoToDmy(heldSebi.given_on)},{' '}
            {heldSebi.reference}
          </p>
          <div className="mt-2">
            <Sure
              label="Withdraw the consents"
              text="Withdraw"
              onSure={() => void run(withdrawSharing)}
            />
            <span className="ml-2 text-fg-muted">Signs out everyone but you.</span>
          </div>
        </>
      ) : (
        <form
          aria-label="Record the consents"
          onSubmit={(e) => {
            e.preventDefault()
            void run(() => recordSharing({ market_data: market, sebi }))
          }}
        >
          <p className="mt-2 text-fg-muted">
            Record the written consents you hold. The app cannot check them, and recording one does
            not give it.
          </p>
          <ConsentFields title="To show the market data" value={market} onChange={setMarket} />
          <ConsentFields title="On SEBI's rules" value={sebi} onChange={setSebi} />
          <button
            type="submit"
            className={`${PRIMARY} mt-3`}
            disabled={!whole(market) || !whole(sebi)}
          >
            I hold these consents: record them
          </button>
        </form>
      )}
    </section>
  )
}

const isoToDmy = (iso: string) => iso.split('-').reverse().join('/')

function ConsentFields({
  title,
  value,
  onChange,
}: {
  title: string
  value: ConsentIn
  onChange: (c: ConsentIn) => void
}) {
  return (
    <fieldset className="mt-3 flex flex-wrap gap-3">
      <legend className="text-fg">{title}</legend>
      <label className="text-fg-muted">
        Given by
        <input
          className={FIELD}
          value={value.given_by}
          onChange={(e) => {
            onChange({ ...value, given_by: e.target.value })
          }}
        />
      </label>
      <label className="text-fg-muted">
        Date
        <input
          type="date"
          className={FIELD}
          value={value.given_on}
          onChange={(e) => {
            onChange({ ...value, given_on: e.target.value })
          }}
        />
      </label>
      <label className="text-fg-muted">
        Reference
        <input
          className={FIELD}
          value={value.reference}
          onChange={(e) => {
            onChange({ ...value, reference: e.target.value })
          }}
        />
      </label>
    </fieldset>
  )
}
