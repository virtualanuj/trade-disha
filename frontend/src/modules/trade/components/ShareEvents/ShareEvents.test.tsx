import { act, fireEvent, render, screen } from '@testing-library/react'

import { makePosition, makeShareEvent } from '../../test/fixtures'
import { mistype } from '../../test/mistype'
import type { ShareEventOut } from '../../types'
import { ShareEvents } from './ShareEvents'

const RIGHTS = makeShareEvent({
  id: 7,
  kind: 'OTHER',
  label: 'Rights',
  note: 'one for four at ₹1,200',
  state: 'by_hand',
  gross: 0,
  net: 0,
  pays_on: null,
})

function setup(events: ShareEventOut[] = [RIGHTS]) {
  const correct = vi.fn().mockResolvedValue({})
  const dismiss = vi.fn().mockResolvedValue({})
  render(
    <ShareEvents events={events} holdings={[makePosition()]} correct={correct} dismiss={dismiss} />,
  )
  return { correct, dismiss }
}

const press = (name: string) =>
  act(async () => {
    fireEvent.click(screen.getByRole('button', { name }))
    await Promise.resolve()
  })
const box = (name: string) => screen.getByRole('spinbutton', { name })
const type = (name: string, value: string) => {
  fireEvent.change(box(name), { target: { value } })
}

describe('the company events on the shares held', () => {
  it('says what was done, what is coming and what waits, the last first', () => {
    const coming = makeShareEvent({ id: 2, symbol: 'TCS', state: 'coming', ex_day: '2026-11-20' })
    setup([makeShareEvent(), coming, RIGHTS])
    expect(screen.getAllByTestId(/^event-/).map((r) => r.dataset.testid)).toEqual([
      'event-7',
      'event-1',
      'event-2',
    ])
    expect(screen.getByTestId('event-1')).toHaveTextContent(
      'RELIANCEFinal dividend of ₹27.00 a share12/11/2026Done₹270 on 14/12/2026',
    )
    expect(screen.getByTestId('event-2')).toHaveTextContent('20/11/2026Coming')
    expect(screen.getByTestId('event-7')).toHaveTextContent('Waits for youone for four at ₹1,200')
    expect(screen.getAllByRole('button', { name: /^Dismiss/ })).toHaveLength(1)
  })

  it('dismisses one that needs nothing, with the reason when it cannot', async () => {
    const { dismiss } = setup()
    dismiss.mockRejectedValueOnce(new Error('no such event waits for you'))
    await press('Dismiss Rights of RELIANCE')
    expect(dismiss).toHaveBeenCalledWith(7)
    expect(screen.getByRole('alert')).toHaveTextContent('no such event waits for you')
  })

  it('says that dismissing a doubt sets the target and stop going again', () => {
    setup([{ ...RIGHTS, kind: 'SUSPECT' }])
    const dismiss = screen.getByRole('button', { name: 'Dismiss Split or bonus? of RELIANCE' })
    expect(dismiss.title).toContain('its target and stop act again')
  })

  it('corrects the holding, starting from what is held', async () => {
    const { correct } = setup()
    await press('Correct RELIANCE')
    expect(box('Shares held')).toHaveValue(10)
    expect(box('Cost of each')).toHaveValue(1290)
    type('Shares held', '12')
    type('Cost of each', '1275')
    type('Cash that came', '-2400')
    await press('Save')
    expect(correct).toHaveBeenCalledWith('RELIANCE', { qty: 12, average: 1275, cash: -2400 })
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('takes another share, such as one a company was split into', async () => {
    const { correct } = setup()
    await press('Correct RELIANCE')
    fireEvent.change(screen.getByRole('textbox', { name: 'Share' }), {
      target: { value: ' jiofin ' },
    })
    await press('Save')
    expect(correct).toHaveBeenCalledWith('JIOFIN', { qty: 10, average: 1290, cash: 0 })
  })

  it('takes none held, and no cost with it', async () => {
    const { correct } = setup()
    await press('Correct RELIANCE')
    type('Shares held', '0')
    type('Cost of each', '')
    await press('Save')
    expect(correct).toHaveBeenCalledWith('RELIANCE', { qty: 0, average: 0, cash: 0 })
  })

  it('sends nothing that is not a number, and keeps the form when refused', async () => {
    const { correct } = setup()
    await press('Correct RELIANCE')
    mistype(box('Cash that came'))
    await press('Save')
    expect(screen.getByRole('alert')).toHaveTextContent('Not changed: one box is not a number')
    await press('Cancel')
    await press('Correct RELIANCE')
    type('Shares held', '1.5')
    await press('Save')
    expect(screen.getByRole('alert')).toHaveTextContent('enter a whole number of shares')
    expect(correct).not.toHaveBeenCalled()
    correct.mockRejectedValueOnce(new Error('withdraw the orders waiting in RELIANCE first'))
    type('Shares held', '5')
    await press('Save')
    expect(screen.getByRole('alert')).toHaveTextContent('withdraw the orders waiting in RELIANCE')
  })
})
