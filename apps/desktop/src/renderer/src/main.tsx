import '@fontsource-variable/geist'
import '@fontsource-variable/geist-mono'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import { ToastProvider } from './components/Toasts'
import { applyTheme } from './features/settings/useTheme'
import { BackendProvider } from './lib/backend'
import './styles/tokens.css'
import './styles/app.css'
import './styles/observability.css'
import './styles/missions.css'
import './styles/models.css'
import './styles/shell.css'
import './styles/pages.css'

// Set the saved theme before the first render, so there is no flash of the wrong one.
applyTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BackendProvider>
      <ToastProvider>
        <App />
      </ToastProvider>
    </BackendProvider>
  </StrictMode>
)
