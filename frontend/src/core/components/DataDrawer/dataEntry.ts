import type { PageEntry } from '../../lib/modules'
import { DataIcon } from '../Icons/Icons'
import { DataPage } from './DataPage'

/** Core's own page, in every app: Data at `#data`, where the Data drawer's link leads. */
export const DATA_PAGE: PageEntry = { id: 'data', label: 'Data', Icon: DataIcon, Page: DataPage }
