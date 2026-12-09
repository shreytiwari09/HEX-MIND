import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

import type { BackendConfig, BackendStatus } from '../../../preload/api'
import { FailedScreen, StartingScreen } from '../components/BackendScreens'
import { createApiClient, type ApiClient } from './api'

interface Backend {
  config: BackendConfig
  api: ApiClient
}

const BackendContext = createContext<Backend | null>(null)

/** The app starts its own backend (PRD D92). This shows "Starting…" or the failure with a
 * Restart button until the backend is ready, then provides an API client for it. The backend
 * gets a new port and token on every start, so the config is read again each time the status
 * becomes ready, and the app below is rebuilt for it. */
export function BackendProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<BackendStatus | null>(null)
  const [ready, setReady] = useState<{ backend: Backend; generation: number } | null>(null)

  useEffect(() => window.hex.onBackendStatus(setStatus), [])

  useEffect(() => {
    if (status?.phase !== 'ready') {
      setReady(null)
      return
    }
    let cancelled = false
    void window.hex.getBackend().then((config) => {
      if (cancelled || !config.token) return
      setReady((previous) => ({
        backend: { config, api: createApiClient(config) },
        generation: (previous?.generation ?? 0) + 1
      }))
    })
    return () => {
      cancelled = true
    }
  }, [status])

  if (!status) return null
  if (status.phase === 'failed') return <FailedScreen status={status} onRestart={() => window.hex.restartBackend()} />
  if (status.phase === 'starting' || !ready) return <StartingScreen />
  return (
    <BackendContext.Provider key={ready.generation} value={ready.backend}>
      {children}
    </BackendContext.Provider>
  )
}

export function useBackend(): Backend {
  const backend = useContext(BackendContext)
  if (!backend) throw new Error('useBackend must be used inside <BackendProvider>')
  return backend
}
