import { act, render, screen } from '@testing-library/react'
import { Suspense } from 'react'

import { later, loadLaterParts } from './later'

function Hello({ name }: { name: string }) {
  return <p>hello {name}</p>
}

describe('later', () => {
  it('suspends until its file is here, then shows', async () => {
    const load = vi.fn(() => Promise.resolve(Hello))
    const Part = later(load)
    expect(load).not.toHaveBeenCalled() // nothing is fetched until it is shown or asked for
    render(
      <Suspense fallback={<p>coming</p>}>
        <Part name="a" />
      </Suspense>,
    )
    expect(screen.getByText('coming')).toBeInTheDocument()
    expect(await screen.findByText('hello a')).toBeInTheDocument()
    expect(load).toHaveBeenCalledOnce()
  })

  it('shows at once, with no fallback, when it was fetched ahead', async () => {
    const load = vi.fn(() => Promise.resolve(Hello))
    const Part = later(load)
    await loadLaterParts()
    render(
      <Suspense fallback={<p>coming</p>}>
        <Part name="b" />
      </Suspense>,
    )
    expect(screen.getByText('hello b')).toBeInTheDocument()
    expect(load).toHaveBeenCalledOnce()
  })

  it('asks again for a file that did not come', async () => {
    let fail = true
    const load = vi.fn(() => (fail ? Promise.reject(new Error('offline')) : Promise.resolve(Hello)))
    const Part = later(load)
    await loadLaterParts() // the failure is not this caller's
    fail = false
    await act(async () => {
      await loadLaterParts()
    })
    render(
      <Suspense fallback={<p>coming</p>}>
        <Part name="c" />
      </Suspense>,
    )
    expect(screen.getByText('hello c')).toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(2)
  })
})
