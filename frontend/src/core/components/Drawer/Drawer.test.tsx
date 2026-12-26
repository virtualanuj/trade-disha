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
})
