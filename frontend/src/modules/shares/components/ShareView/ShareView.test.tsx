import { render, screen } from '@testing-library/react'

import { makeDetail, makeShare, makeShareLive } from '../../test/fixtures'
import type { ShareDetailOut } from '../../types'
import { ShareView } from './ShareView'

const show = (detail: Partial<ShareDetailOut>) =>
  render(
    <ShareView
      share={makeShare()}
      live={makeShareLive()}
      detail={makeDetail(detail)}
      unavailable={null}
    />,
  )

describe('ShareView in an auction', () => {
  it('shows what the auction would trade at, beside the last price', () => {
    show({ iep: 1306.5, ieq: 12_000 })
    expect(screen.getByTestId('share-auction')).toHaveTextContent(
      'The auction would trade 12,000 at 1,306.50 (+0.5%) as its orders stand now',
    )
  })

  it('shows nothing of it in continuous trading', () => {
    show({})
    expect(screen.queryByTestId('share-auction')).toBeNull()
  })
})
