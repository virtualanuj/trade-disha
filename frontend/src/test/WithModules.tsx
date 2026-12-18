import type { ReactNode } from 'react'

import { ModulesContext } from '../lib/modules'
import { MODULES } from '../lib/registry'

/** the full app's modules around a component under test, as `App` gives them (E77.9) */
export function WithModules({ children }: { children: ReactNode }) {
  return <ModulesContext value={MODULES}>{children}</ModulesContext>
}
