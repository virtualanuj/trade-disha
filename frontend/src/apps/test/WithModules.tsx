import type { ReactNode } from 'react'

import { ModulesContext } from '../../core/lib/modules'
import { APP } from '../full'

/** the full app's modules around a component under test, as `App` gives them (E77.9) */
export function WithModules({ children }: { children: ReactNode }) {
  return <ModulesContext value={APP.modules}>{children}</ModulesContext>
}
