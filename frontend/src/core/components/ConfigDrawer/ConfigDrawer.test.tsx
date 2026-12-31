import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { ConfigRejected } from '../../api/client'
import type { ConfigVersionOut, ParameterField, ParametersOut } from '../../api/types'
import { fmtIstTime } from '../../lib/format'
import { DRAWER_HOST } from '../Drawer/Drawer'
import { WithModules } from '../../../apps/test/WithModules'
import { ConfigDrawer, type ConfigApi } from './ConfigDrawer'

const v1: ParametersOut = {
  version: 1,
  tag: 'initial',
  created_ts: 1_794_800_000_000,
  params: {
    core: { news: { poll_seconds: 180 } },
    nse: {
      bias: { entry_threshold: 0.5, neutral_band: 0.2 },
      signal: { entry_mode: 'minute_close', last_signal_time: '15:00:00' },
      factors: { ema_cross: 'on', pcr: 'off', gift_nifty: 'on' },
    },
    bullion: {
      factors: {
        gold: { ema_cross: 'on', peer_metal: 'on' },
        silver: { ema_cross: 'on', peer_metal: 'on' },
      },
    },
    trade: { hints: { stop_share: 0.6 }, bank: { opening_balance: 2_500_000 } },
  },
  sections: [
    { name: 'core', label: 'Shared', shared: true },
    { name: 'nse', label: 'NIFTY', shared: false },
    { name: 'bullion', label: 'Bullion', shared: false },
    { name: 'trade', label: 'Trades', shared: true },
  ],
}

const NIFTY = { name: 'nse', label: 'NIFTY', shared: false }
const BULLION = { name: 'bullion', label: 'Bullion', shared: false }
const TRADES = { name: 'trade', label: 'Trades', shared: true }
const SHARED = { name: 'core', label: 'Shared', shared: true }

function field(
  path: string,
  kind: ParameterField['kind'],
  more: Partial<ParameterField> = {},
): ParameterField {
  const [section = '', group = '', ...rest] = path.split('.')
  return {
    path,
    group: `${section}.${group}`,
    key: rest.join('.'),
    label: `NIFTY · ${group}`,
    kind,
    help: `help for ${path}`,
    ge: null,
    gt: null,
    le: null,
    lt: null,
    choices: null,
    default: null,
    higher: null,
    lower: null,
    doc: '',
    optional: false,
    when_empty: null,
    ...more,
  }
}

const fields = [
  field('nse.bias.entry_threshold', 'number', {
    gt: 0,
    le: 1,
    default: 0.5,
    higher: 'fewer signals',
    lower: 'more signals',
    doc: 'signal.md §7.2',
  }),
  field('nse.bias.neutral_band', 'number', { default: 0.25 }),
  field('nse.signal.entry_mode', 'choice', { choices: ['minute_close', 'trigger'] }),
  field('nse.signal.last_signal_time', 'time', {
    default: '15:00',
    higher: 'fire later',
    lower: 'stop earlier',
  }),
]

const history: ConfigVersionOut[] = [
  {
    version: 2,
    tag: 'higher bar',
    created_ts: 1_794_810_000_000,
    source: 'edit',
    reverted_from: null,
    active: true,
    changed: [NIFTY],
  },
  {
    version: 1,
    tag: 'initial',
    created_ts: 1_794_800_000_000,
    source: 'seed',
    reverted_from: null,
    active: false,
    changed: [SHARED, NIFTY, BULLION, TRADES],
  },
]

function setup(over: Partial<ConfigApi> = {}, parameters: ParametersOut = v1) {
  const api: ConfigApi = {
    schema: vi.fn().mockResolvedValue(fields),
    save: vi.fn().mockResolvedValue({ ...v1, version: 2, tag: 'higher bar' }),
    versions: vi.fn().mockResolvedValue(history),
    revert: vi.fn().mockResolvedValue({ ...v1, version: 3, tag: 'Revert to v1' }),
    setFactor: vi.fn().mockResolvedValue({ ...v1, version: 2, tag: 'Factor NIFTY.ema_cross: off' }),
    ...over,
  }
  const onSaved = vi.fn()
  const onClose = vi.fn()
  const view = render(
    <ConfigDrawer
      parameters={parameters}
      effectiveFrom={null}
      onSaved={onSaved}
      onClose={onClose}
      api={api}
    />,
    { wrapper: WithModules },
  )
  return { api, onSaved, onClose, ...view }
}

async function openEditor() {
  return screen.findByLabelText('nse.bias.entry_threshold')
}

describe('ConfigDrawer', () => {
  it('shows the version and tag in force in its header', async () => {
    setup()
    await openEditor()
    const header = screen.getByTitle('Close config')
    expect(header).toHaveTextContent('in force: v1 initial')
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('lists every field with its value, help and range hint at the input', async () => {
    setup()
    const entry = await openEditor()
    expect(entry).toHaveValue('0.5')
    expect(screen.getByText('help for nse.bias.entry_threshold')).toBeVisible()
    expect(entry).toHaveAccessibleDescription('> 0, ≤ 1')
    expect(screen.getByLabelText('nse.signal.last_signal_time')).toHaveAccessibleDescription(
      'HH:MM IST',
    )
    expect(screen.getByLabelText('nse.signal.entry_mode')).not.toHaveAttribute('aria-describedby')
    expect(screen.getByLabelText('nse.signal.entry_mode')).toHaveValue('minute_close')
    expect(screen.getByLabelText('nse.signal.last_signal_time')).toHaveValue('15:00')
    expect(screen.getByRole('button', { name: 'Save as v2' })).toBeDisabled()
  })

  it('opens wide, about two thirds of the window', async () => {
    setup()
    await openEditor()
    expect(screen.getByTestId('config-panel').className).toContain('w-[min(100%,max(600px,66vw))]')
  })

  it('opens in the main area, leaving the top bar and the rates band uncovered', async () => {
    const host = document.createElement('main')
    host.id = DRAWER_HOST
    document.body.append(host)
    try {
      setup()
      await openEditor()
      expect(host).toContainElement(screen.getByTestId('config-panel'))
      expect(host).toContainElement(screen.getByTestId('config-backdrop'))
      expect(screen.getByTestId('config-panel').className).toContain('absolute')
    } finally {
      host.remove()
    }
  })

  it('explains raising and lowering, the default and where to read more', async () => {
    setup()
    await openEditor()
    const row = screen.getByTestId('cfg-row-nse.bias.entry_threshold')
    expect(within(row).getByText('Higher:')).toBeVisible()
    expect(row).toHaveTextContent('Higher: fewer signals')
    expect(row).toHaveTextContent('Lower: more signals')
    expect(row).toHaveTextContent('default 0.5')
    expect(row).toHaveTextContent('signal.md §7.2')
    expect(row).not.toHaveTextContent('differs')
    // a time reads later / earlier
    const time = screen.getByTestId('cfg-row-nse.signal.last_signal_time')
    expect(time).toHaveTextContent('Later: fire later')
    expect(time).toHaveTextContent('Earlier: stop earlier')
    // the saved value is not the default: it is marked
    expect(screen.getByTestId('cfg-row-nse.bias.neutral_band')).toHaveTextContent(
      'default 0.25 · in force differs',
    )
    // a choice has no raise / lower lines and no default here
    const choice = screen.getByTestId('cfg-row-nse.signal.entry_mode')
    expect(choice).not.toHaveTextContent('Higher')
    expect(choice).not.toHaveTextContent('default')
  })

  it('saves changed values under a tag and reports the new version', async () => {
    const { api, onSaved } = setup()
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.6' } })
    expect(screen.getByText('was 0.5')).toBeInTheDocument()
    expect(screen.getByText(/^1 value changed/)).toHaveTextContent(
      '1 value changed. The bias and the signals take a save from the next minute close; the rest, such as the trades and the bank, at once.',
    )
    const save = screen.getByRole('button', { name: 'Save as v2' })
    expect(save).toBeDisabled() // no tag yet
    fireEvent.change(screen.getByLabelText('Tag for this version'), {
      target: { value: ' higher bar ' },
    })
    expect(save).toBeEnabled()
    fireEvent.click(save)

    await vi.waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1)
    })
    expect(api.save).toHaveBeenCalledWith('higher bar', {
      nse: {
        bias: { entry_threshold: 0.6, neutral_band: 0.2 },
        signal: { entry_mode: 'minute_close', last_signal_time: '15:00' },
        factors: v1.params.nse?.factors, // the switches in force go along untouched
      },
      core: v1.params.core, // the other sections too
      bullion: v1.params.bullion,
      trade: v1.params.trade,
    })
    const [saved, from] = onSaved.mock.calls[0] as [ParametersOut, number]
    expect(saved.version).toBe(2)
    expect(from % 60_000).toBe(0)
  })

  it('shows when the version in force applies from, whoever saved it', async () => {
    const { api, onSaved, rerender } = setup()
    const page = (effectiveFrom: number | null) => (
      <ConfigDrawer
        parameters={v1}
        effectiveFrom={effectiveFrom}
        onSaved={onSaved}
        onClose={vi.fn()}
        api={api}
      />
    )
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.6' } })
    fireEvent.change(screen.getByLabelText('Tag for this version'), { target: { value: 't' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save as v2' }))
    await vi.waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1)
    })
    const [, from] = onSaved.mock.calls[0] as [ParametersOut, number]
    rerender(page(from)) // the store now holds this save's minute
    expect(screen.getByRole('status')).toHaveTextContent(
      `the bias and signals from ${fmtIstTime(from)}`,
    )

    // later, another tab reverts: its parameters frame brings a later minute
    const later = from + 5 * 60_000
    rerender(page(later))
    expect(screen.getByRole('status')).toHaveTextContent(
      `the bias and signals from ${fmtIstTime(later)}`,
    )
  })

  it('saves a time that may be left empty only once one is typed', async () => {
    const moveTime = field('core.storage.move_time', 'time', {
      label: 'Shared · storage',
      optional: true,
      when_empty: '08:00',
    })
    const { api } = setup({ schema: vi.fn().mockResolvedValue([...fields, moveTime]) })
    await openEditor()
    const box = screen.getByLabelText('core.storage.move_time')
    expect(box).toHaveValue('')
    expect(screen.getByText('HH:MM IST; empty: 08:00')).toBeInTheDocument()
    fireEvent.change(box, { target: { value: '00:30' } })
    fireEvent.change(screen.getByLabelText('Tag for this version'), {
      target: { value: 'move after midnight' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save as v2' }))
    await waitFor(() => {
      expect(api.save).toHaveBeenCalled()
    })
    const [, sent] = vi.mocked(api.save).mock.calls[0] ?? []
    expect(sent?.core).toEqual({ ...v1.params.core, storage: { move_time: '00:30' } })
  })

  it('shows what the server refused beside the field or its group, and keeps the draft', async () => {
    const save = vi.fn().mockRejectedValue(
      new ConfigRejected([
        { field: 'nse.bias.entry_threshold', message: 'Input should be less than or equal to 1' },
        { field: 'nse.bias', message: 'neutral_band must be below entry_threshold' },
      ]),
    )
    const { onSaved } = setup({ save })
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '7' } })
    fireEvent.change(screen.getByLabelText('Tag for this version'), { target: { value: 't' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save as v2' }))

    expect(await screen.findByText('Input should be less than or equal to 1')).toBeInTheDocument()
    expect(screen.getByText('neutral_band must be below entry_threshold')).toBeInTheDocument()
    expect(entry).toHaveAttribute('aria-invalid', 'true')
    expect(entry).toHaveValue('7')
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('discard puts the values in force back', async () => {
    setup()
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.9' } })
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(entry).toHaveValue('0.5')
  })

  it('keeps unsaved edits when a new version arrives and takes the rest from it', async () => {
    const { rerender, api } = setup()
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.9' } })
    rerender(
      <ConfigDrawer
        onClose={vi.fn()}
        parameters={{
          ...v1,
          version: 2,
          params: {
            ...v1.params,
            nse: { ...v1.params.nse, bias: { entry_threshold: 0.6, neutral_band: 0.2 } },
          },
        }}
        effectiveFrom={null}
        onSaved={vi.fn()}
        api={api}
      />,
    )
    expect(screen.getByLabelText('nse.bias.entry_threshold')).toHaveValue('0.9')
    expect(screen.getByLabelText('nse.bias.neutral_band')).toHaveValue('0.2')
    expect(screen.getByText('was 0.6')).toBeInTheDocument()
  })

  it('is a drawer that asks to close on Escape, the backdrop or either close control', async () => {
    const { onClose } = setup()
    await openEditor()
    expect(screen.getByRole('dialog', { name: 'Config' })).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.click(screen.getByTestId('config-backdrop'))
    fireEvent.click(screen.getByRole('button', { name: 'Close config' }))
    fireEvent.click(screen.getByTitle('Close config'))
    expect(onClose).toHaveBeenCalledTimes(4)
  })

  it('asks before closing while a value is changed and not saved', async () => {
    const { onClose } = setup()
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.9' } })
    fireEvent.click(screen.getByTestId('config-backdrop'))
    expect(onClose).not.toHaveBeenCalled()
    expect(screen.getByTestId('config-unsaved')).toHaveTextContent(
      'Close and lose 1 changed value?',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Keep editing' }))
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    fireEvent.click(screen.getByTestId('config-backdrop'))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('keeps unsaved edits while another tab shows', async () => {
    setup()
    const entry = await openEditor()
    fireEvent.change(entry, { target: { value: '0.9' } })
    fireEvent.change(screen.getByLabelText('Tag for this version'), {
      target: { value: 'higher bar' },
    })
    fireEvent.click(screen.getByRole('tab', { name: /^Factors/ }))
    expect(screen.queryByLabelText('nse.bias.entry_threshold')).not.toBeVisible()
    fireEvent.click(screen.getByRole('tab', { name: 'Parameters' }))
    expect(screen.getByLabelText('nse.bias.entry_threshold')).toHaveValue('0.9')
    expect(screen.getByLabelText('Tag for this version')).toHaveValue('higher bar')
  })

  it('explains each factor on the line below its name', async () => {
    setup()
    await openEditor()
    fireEvent.click(screen.getByRole('tab', { name: 'Factors · 1 off' }))
    const tab = screen.getByTestId('factors-tab')
    expect(within(tab).getAllByText(/Put-call ratio over ATM/)[0]).toBeVisible()
  })

  it('history lists the versions and reverts to an old one under a tag', async () => {
    const { api, onSaved } = setup({}, { ...v1, version: 2, tag: 'higher bar' })
    fireEvent.click(screen.getByRole('tab', { name: 'Versions' }))

    const newest = await screen.findByTestId('config-version-2')
    expect(newest).toHaveTextContent('higher bar')
    expect(newest).toHaveTextContent('in force')
    expect(within(newest).queryByRole('button')).not.toBeInTheDocument()
    const oldest = screen.getByTestId('config-version-1')
    expect(oldest).toHaveTextContent('from the seed files')

    fireEvent.click(within(oldest).getByRole('button', { name: 'Revert to version 1' }))
    const tag = screen.getByLabelText('Tag for the reverted version')
    expect(tag).toHaveValue('Revert to v1')
    fireEvent.change(tag, { target: { value: 'back to the start' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm revert' }))

    await vi.waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1)
    })
    expect(api.revert).toHaveBeenCalledWith(1, 'back to the start', false)
  })

  it("lists the versions that changed this app's sections, and every one with Show all", async () => {
    const bullionOnly: ConfigVersionOut = {
      version: 3,
      tag: 'bullion edit',
      created_ts: 1_794_820_000_000,
      source: 'edit',
      reverted_from: null,
      active: false,
      changed: [BULLION],
    }
    const split: ConfigVersionOut = { ...bullionOnly, version: 4, tag: 'split', changed: [] }
    const nseApp: ParametersOut = { ...v1, version: 2, sections: [SHARED, NIFTY, TRADES] }
    setup({ versions: vi.fn().mockResolvedValue([split, bullionOnly, ...history]) }, nseApp)
    fireEvent.click(screen.getByRole('tab', { name: 'Versions' }))

    const two = await screen.findByTestId('config-version-2')
    expect(two).toHaveTextContent('changed NIFTY')
    expect(screen.getByTestId('config-version-1')).toHaveTextContent(
      'changed Shared · NIFTY · Bullion · Trades',
    )
    expect(screen.queryByTestId('config-version-3')).not.toBeInTheDocument()
    expect(screen.queryByTestId('config-version-4')).not.toBeInTheDocument()
    expect(screen.getByTestId('config-history')).toHaveTextContent(
      'The versions that changed Shared · NIFTY · Trades; 2 others hidden.',
    )

    fireEvent.click(screen.getByRole('checkbox', { name: 'Show all' }))
    expect(screen.getByTestId('config-version-3')).toHaveTextContent('changed Bullion')
    expect(screen.getByTestId('config-version-4')).toHaveTextContent('no value changed')
  })

  it("a revert restores this app's markets, and the shared settings only when ticked", async () => {
    const { api } = setup({}, { ...v1, version: 2, tag: 'higher bar' })
    fireEvent.click(screen.getByRole('tab', { name: 'Versions' }))
    const oldest = await screen.findByTestId('config-version-1')
    fireEvent.click(within(oldest).getByRole('button', { name: 'Revert to version 1' }))

    expect(oldest).toHaveTextContent('Restores NIFTY · Bullion as in v1')
    const shared = within(oldest).getByRole('checkbox', {
      name: 'also restore shared settings (news, hints, bank)',
    })
    expect(shared).not.toBeChecked()
    fireEvent.click(shared)
    fireEvent.click(screen.getByRole('button', { name: 'Confirm revert' }))
    await vi.waitFor(() => {
      expect(api.revert).toHaveBeenCalledWith(1, 'Revert to v1', true)
    })
  })

  describe('factors', () => {
    async function openFactors() {
      fireEvent.click(await screen.findByRole('tab', { name: 'Factors · 1 off' }))
      return screen.getByTestId('factors-tab')
    }

    it('has no factor fields in the typed form', async () => {
      setup()
      await openEditor()
      expect(screen.queryByRole('switch')).toBeNull()
    })

    it('lists each index and metal with its switches as in force', async () => {
      setup()
      const tab = await openFactors()
      expect(within(tab).queryByText('BANK NIFTY')).toBeNull() // removed
      expect(within(tab).getByRole('switch', { name: 'NIFTY: Put-call ratio' })).toHaveAttribute(
        'aria-checked',
        'false',
      )
      expect(within(tab).getByRole('switch', { name: 'NIFTY: GIFT Nifty gap' })).toHaveAttribute(
        'aria-checked',
        'true',
      )
      expect(within(tab).getByRole('switch', { name: 'GOLD: Other metal’s trend' })).toBeEnabled()
      expect(within(tab).getByText('1 off')).toBeInTheDocument()
    })

    it('saves a flip at once as a version, waiting for the server', async () => {
      let done: (p: ParametersOut) => void = () => undefined
      const pending = new Promise<ParametersOut>((resolve) => {
        done = resolve
      })
      const { api, onSaved } = setup({ setFactor: vi.fn().mockReturnValue(pending) })
      const tab = await openFactors()
      const ema = within(tab).getByRole('switch', { name: 'NIFTY: EMA crossover' })
      fireEvent.click(ema)
      expect(api.setFactor).toHaveBeenCalledWith('NIFTY', 'ema_cross', false)
      expect(ema).toBeDisabled()
      expect(within(tab).getByText('saving…')).toBeInTheDocument()
      done({ ...v1, version: 2, tag: 'Factor NIFTY.ema_cross: off' })
      await waitFor(() => {
        expect(onSaved).toHaveBeenCalledTimes(1)
      })
      expect(api.save).not.toHaveBeenCalled() // no typed tag: the server names the version
    })

    it('turns a factor back on', async () => {
      const { api } = setup()
      const tab = await openFactors()
      fireEvent.click(within(tab).getByRole('switch', { name: 'NIFTY: Put-call ratio' }))
      expect(api.setFactor).toHaveBeenCalledWith('NIFTY', 'pcr', true)
    })

    it('shows why a flip was refused and saves nothing', async () => {
      const refused = new ConfigRejected([
        { field: 'factors', message: 'NIFTY has no factor nope' },
      ])
      const { onSaved } = setup({ setFactor: vi.fn().mockRejectedValue(refused) })
      const tab = await openFactors()
      fireEvent.click(within(tab).getByRole('switch', { name: 'NIFTY: EMA crossover' }))
      expect(await within(tab).findByRole('alert')).toHaveTextContent('NIFTY has no factor nope')
      expect(onSaved).not.toHaveBeenCalled()
    })
  })
})
