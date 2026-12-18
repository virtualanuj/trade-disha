import type { FrontendModule } from '../../core/lib/modules'

/**
 * The macro module (E77.9; the backend's `tradedisha.macro`): the currency futures, crude
 * and the metals' prices that feed both markets' macro votes. It has no tabs and no frames
 * of its own: its readings reach the page as evidence rows in each market's bias.
 */
export const MACRO: FrontendModule = {
  name: 'macro',
  hello: () => undefined,
  frames: {},
}
