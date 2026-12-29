import { fireEvent, render, screen } from '@testing-library/react'

import { Drawer, DRAWER_HOST } from './Drawer'

describe('Drawer', () => {
  it('opens in the drawer host, named, and closes four ways', () => {
    const host = document.createElement('main')
    host.id = DRAWER_HOST
    document.body.append(host)
    try {
      const onClose = vi.fn()
      render(
        <Drawer name="Data" subtitle="what is stored" onClose={onClose}>
          <p>inside</p>
        </Drawer>,
      )
      const panel = screen.getByRole('dialog', { name: 'Data' })
      expect(host).toContainElement(panel)
      expect(screen.getByTestId('data-panel')).toBe(panel)
      expect(panel).toHaveTextContent('what is stored')
      fireEvent.keyDown(window, { key: 'Escape' })
      fireEvent.click(screen.getByTestId('data-backdrop'))
      fireEvent.click(screen.getByRole('button', { name: 'Close data' }))
      fireEvent.click(screen.getByTitle('Close data'))
      expect(onClose).toHaveBeenCalledTimes(4)
    } finally {
      host.remove()
    }
  })

  it('asks before it closes on unsaved changes, whichever way it is closed', () => {
    const onClose = vi.fn()
    render(
      <Drawer name="Config" unsaved="2 changed values" onClose={onClose}>
        <p>inside</p>
      </Drawer>,
    )
    const ways = [
      () => fireEvent.keyDown(window, { key: 'Escape' }),
      () => fireEvent.click(screen.getByTestId('config-backdrop')),
      () => fireEvent.click(screen.getByRole('button', { name: 'Close config' })),
      () => fireEvent.click(screen.getByTitle('Close config')),
    ]
    for (const close of ways) {
      expect(screen.queryByTestId('config-unsaved')).not.toBeInTheDocument()
      close()
      expect(screen.getByTestId('config-unsaved')).toHaveTextContent(
        'Close and lose 2 changed values?',
      )
      fireEvent.click(screen.getByRole('button', { name: 'Keep editing' }))
    }
    expect(onClose).not.toHaveBeenCalled()
    ways[0]?.()
    fireEvent.click(screen.getByRole('button', { name: 'Close and lose them' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('takes Escape as "keep editing" while it asks, and stops asking once nothing is unsaved', () => {
    const onClose = vi.fn()
    const drawer = (unsaved?: string) => (
      <Drawer name="Config" unsaved={unsaved} onClose={onClose}>
        <p>inside</p>
      </Drawer>
    )
    const { rerender } = render(drawer('1 changed value'))
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('config-unsaved')).not.toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    rerender(drawer()) // saved meanwhile
    expect(screen.queryByTestId('config-unsaved')).not.toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('leaves a box with text in it on Escape, and closes on the next', () => {
    const onClose = vi.fn()
    render(
      <Drawer name="Logs" onClose={onClose}>
        <input aria-label="Search" defaultValue="timeout" />
        <input aria-label="Empty" />
        <input aria-label="Tick" type="checkbox" defaultChecked />
      </Drawer>,
    )
    const search = screen.getByRole('textbox', { name: 'Search' })
    search.focus()
    fireEvent.keyDown(search, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    expect(search).not.toHaveFocus()
    expect(search).toHaveValue('timeout') // what was typed stays
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)

    screen.getByRole('textbox', { name: 'Empty' }).focus()
    fireEvent.keyDown(window, { key: 'Escape' })
    screen.getByRole('checkbox', { name: 'Tick' }).focus()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(3)
  })

  it('is two thirds of the window by default, three quarters when wide, nearly all when full', () => {
    const { rerender } = render(
      <Drawer name="Data" onClose={vi.fn()}>
        <p>inside</p>
      </Drawer>,
    )
    expect(screen.getByTestId('data-panel').className).toContain('w-[min(100%,max(600px,66vw))]')
    rerender(
      <Drawer name="Data" onClose={vi.fn()} width="wide">
        <p>inside</p>
      </Drawer>,
    )
    expect(screen.getByTestId('data-panel').className).toContain('w-[min(100%,max(600px,76vw))]')
    rerender(
      <Drawer name="Data" onClose={vi.fn()} width="full">
        <p>inside</p>
      </Drawer>,
    )
    expect(screen.getByTestId('data-panel').className).toContain('w-[min(100%,max(600px,96vw))]')
  })

  it('has room in its header for a control of its own, which does not close it', () => {
    const onClose = vi.fn()
    render(
      <Drawer name="Data" onClose={onClose} actions={<button type="button">Elsewhere</button>}>
        <p>inside</p>
      </Drawer>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Elsewhere' }))
    expect(onClose).not.toHaveBeenCalled()
  })

  it('leaves Escape to an open tooltip first', () => {
    const onClose = vi.fn()
    render(
      <Drawer name="Config" onClose={onClose}>
        <div role="tooltip">help</div>
      </Drawer>,
    )
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
  })

  it('leaves Escape to a dialog it has opened over itself', () => {
    const onClose = vi.fn()
    const { rerender } = render(
      <Drawer name="Watchlists" onClose={onClose}>
        <div role="dialog" aria-label="Paper order">
          a ticket
        </div>
      </Drawer>,
    )
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    rerender(
      <Drawer name="Watchlists" onClose={onClose}>
        <p>inside</p>
      </Drawer>,
    )
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledOnce()
  })
})
