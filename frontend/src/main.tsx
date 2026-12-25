import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { APP } from '@app/modules'

import App from './core/App'
import { Gate } from './core/components/Gate/Gate'
import './index.css'

const root = document.getElementById('root')
if (!root) {
  throw new Error('#root missing')
}
createRoot(root).render(
  <StrictMode>
    <Gate>
      <App app={APP} />
    </Gate>
  </StrictMode>,
)
