import { fireEvent, render, screen } from '@testing-library/react'

import { menuEntries, type FrontendModule, type MenuEntry } from '../../lib/modules'
import { Drawer } from '../Drawer/Drawer'
import { ModuleMenus } from './ModuleMenus'

const Icon = () => null
const pane = (name: string) =>
  function Pane({ onClose }: { onClose: () => void }) {
    return (
      <Drawer name={name} onClose={onClose}>
        in {name}
      </Drawer>
    )
  }
const entry = (id: string, over: Partial<MenuEntry> = {}): MenuEntry => ({
  menu: 'Things',
  id,
  label: id,
  Icon,
  Drawer: pane(id),
  ...over,
})
const module = (name: string, menus: MenuEntry[]): FrontendModule => ({
  name,
  hello: () => undefined,
  frames: {},
  menus,
})

describe('ModuleMenus', () => {
  it('draws one menu for each name, its entries under it, and opens an entry’s drawer', () => {
    const onDrawer = vi.fn()
    const entries = [entry('One'), entry('Two'), entry('Three', { menu: 'Others' })]
    render(<ModuleMenus entries={entries} onDrawer={onDrawer} />)
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual(['Things', 'Others'])
    fireEvent.click(screen.getByRole('button', { name: 'Things' }))
    expect(screen.getAllByRole('menuitem').map((b) => b.textContent)).toEqual(['One', 'Two'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'Two' }))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Two' })).toHaveTextContent('in Two')
    expect(onDrawer).toHaveBeenLastCalledWith('Two', 'Things')
    fireEvent.click(screen.getByRole('button', { name: 'Close two' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(onDrawer).toHaveBeenLastCalledWith(null, null)
  })

  it('closes its menu at Escape and draws nothing with no entries', () => {
    const { rerender } = render(<ModuleMenus entries={[entry('One')]} />)
    fireEvent.click(screen.getByRole('button', { name: 'Things' }))
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    rerender(<ModuleMenus entries={[]} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('menuEntries', () => {
  it('takes the running modules’ entries in their order, without those that need another', () => {
    const a = module('a', [entry('One')])
    const b = module('b', [entry('Two', { needs: 'a' }), entry('Three')])
    expect(menuEntries([a, b]).map((e) => e.id)).toEqual(['One', 'Two', 'Three'])
    expect(menuEntries([b]).map((e) => e.id)).toEqual(['Three'])
  })
})
