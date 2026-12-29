import { render, screen } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import { T0 } from '../../../../core/test/fixtures'
import { makeShareEvent } from '../../test/fixtures'
import { ShareNews } from './ShareNews'

const story = {
  heading: 'Reliance to add capacity',
  summary: 'More of the same.',
  link: 'https://example.com/story',
  published_ts: T0,
  symbols: ['RELIANCE'],
}

describe('ShareNews', () => {
  it("shows the open share's headlines and its company events", async () => {
    const asked = stubFetch([], 200, {
      '/news': [story],
      '/events': [
        makeShareEvent({ ex_day: '2999-01-05' }),
        makeShareEvent({ kind: 'BONUS', gives: 2, ex_day: '2001-01-01' }),
      ],
    })
    render(<ShareNews symbol="RELIANCE" />)
    const link = await screen.findByRole('link', { name: 'Reliance to add capacity' })
    expect(link).toHaveAttribute('href', 'https://example.com/story')
    expect(asked.map((a) => a.path).sort()).toEqual([
      '/api/shares/RELIANCE/events',
      '/api/shares/RELIANCE/news',
    ])
    // the one to come is first and marked; an event from years ago is left out
    const rows = (await screen.findByText('to come')).closest('ul')?.querySelectorAll('li')
    expect([...(rows ?? [])].map((r) => r.textContent)).toEqual([
      '05/01/2999Dividend ₹19.50 · Interimto come',
    ])
  })

  it('says so when there are none, and why when the server refuses', async () => {
    stubFetch([])
    const { unmount } = render(<ShareNews symbol="RELIANCE" />)
    expect(await screen.findByText('None in the last days')).toBeInTheDocument()
    expect(screen.getByText('None in the last year or to come')).toBeInTheDocument()
    unmount()

    stubFetch({ detail: 'log in to fetch the headlines' }, 409)
    render(<ShareNews symbol="TCS" />)
    expect(await screen.findAllByText('log in to fetch the headlines')).toHaveLength(2)
  })
})
