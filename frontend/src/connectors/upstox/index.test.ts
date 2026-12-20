import { makeHealth } from '../../core/test/fixtures'
import { UPSTOX } from './index'

/* Upstox's chip beside Admin (E85): the way to its drawer when the token needs the trader */

const chip = (over: Parameters<typeof makeHealth>[0]) => UPSTOX.tools[0]?.chip?.(makeHealth(over))

it('shows a chip while the Analytics Token is chosen and missing or no longer good', () => {
  expect(chip({ login: 'token', auth: 'missing' })?.text).toBe('Upstox token')
  expect(chip({ login: 'token', auth: 'expired' })?.text).toBe('Upstox token expired')
  expect(chip({ login: 'token', auth: 'valid' })).toBeNull()
})

it('shows none on the daily login, whose Login button says it', () => {
  expect(chip({ login: 'daily', auth: 'missing' })).toBeNull()
  expect(chip({ login: 'daily', auth: 'expired' })).toBeNull()
})
