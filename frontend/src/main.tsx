import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { APP } from '@app/modules'

import App from './core/App'
import './index.css'

const root = document.getElementById('root')
if (!root) {
  throw new Error('#root missing')
}
createRoot(root).render(
  <StrictMode>
    <App app={APP} />
  </StrictMode>,
)
