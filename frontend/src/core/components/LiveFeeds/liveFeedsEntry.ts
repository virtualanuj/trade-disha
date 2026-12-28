import type { PageEntry } from '../../lib/modules'
import { LiveFeedsIcon } from '../Icons/Icons'
import { LiveFeedsPage } from './LiveFeedsPage'

/** Core's own page, in every app: the live feeds at `#feeds`, where the Live Feeds drawer's
 * link leads. `#data` is its older name, for links kept from then. */
export const LIVE_FEEDS_PAGE: PageEntry = {
  id: 'feeds',
  also: ['data'],
  label: 'Live Feeds',
  Icon: LiveFeedsIcon,
  Page: LiveFeedsPage,
}
