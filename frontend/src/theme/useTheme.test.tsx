import { fireEvent, render, screen } from '@testing-library/react'
import { useEffect } from 'react'

import { useTheme } from './useTheme'
import type { Theme } from './useTheme'

/** What a child's effect sees, as the price chart's do when they read the CSS colours. */
const seen: (string | undefined)[] = []

function Child({ theme }: { theme: Theme }) {
  useEffect(() => {
    seen.push(document.documentElement.dataset.theme)
  }, [theme])
  return null
}

function Page() {
  const [theme, flip] = useTheme()
  return (
    <>
      <button onClick={flip}>toggle</button>
      <Child theme={theme} />
    </>
  )
}

describe('useTheme', () => {
  beforeEach(() => {
    seen.length = 0
    delete document.documentElement.dataset.theme
  })

  it('applies the theme before a child’s effects read it, on load and on a toggle', () => {
    localStorage.setItem('tradedisha.theme', 'light')
    render(<Page />)
    expect(seen).toEqual(['light']) // the chart's first colours are the light ones
    fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
    expect(seen).toEqual(['light', 'dark'])
  })
})
