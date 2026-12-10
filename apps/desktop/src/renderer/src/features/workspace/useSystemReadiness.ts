import { useCallback, useEffect, useState } from 'react'

import type { ApiClient, SystemReadiness } from '../../lib/api'

export interface SystemReadinessState {
  /** Null until the first answer (or when the backend cannot say). */
  readiness: SystemReadiness | null
  /** Download the sandbox images that are missing. */
  downloadImages: () => void
  /** Open Docker Desktop (it is installed but not running). */
  startDocker: () => void
  /** Why Docker Desktop could not be opened, from the last try. */
  dockerStartError: string | null
  refresh: () => void
}

const IDLE_POLL_MS = 15000
/** While Docker, Git or an image is missing, the user is probably fixing it right now. */
const SETUP_POLL_MS = 3000
const PULL_POLL_MS = 2000

/** How long to wait before asking again. */
export function pollDelay(readiness: SystemReadiness): number {
  if (readiness.pull.state === 'pulling') return PULL_POLL_MS
  const missingImage = Object.values(readiness.images).some((present) => !present)
  return !readiness.docker || !readiness.git || missingImage ? SETUP_POLL_MS : IDLE_POLL_MS
}

/** Docker, sandbox images and Git on this computer (PRD D92). Checks again while images download. */
export function useSystemReadiness(api: ApiClient, enabled: boolean): SystemReadinessState {
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null)
  const [tick, setTick] = useState(0)
  const [dockerStartError, setDockerStartError] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let delay = IDLE_POLL_MS
    const run = async (): Promise<void> => {
      try {
        const next = await api.get<SystemReadiness>('/system/readiness')
        if (cancelled) return
        delay = pollDelay(next)
        setReadiness(next)
      } catch {
        if (cancelled) return
        setReadiness(null)
        delay = IDLE_POLL_MS
      }
      timer = setTimeout(run, delay)
    }
    void run()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [api, enabled, tick])

  const refresh = useCallback(() => setTick((n) => n + 1), [])
  const downloadImages = useCallback(() => {
    void api
      .post('/sandbox/images')
      .catch(() => undefined)
      .finally(refresh)
  }, [api, refresh])

  const startDocker = useCallback(() => {
    setDockerStartError(null)
    void api
      .post('/system/docker/start')
      .catch((err: unknown) => {
        setDockerStartError(err instanceof Error ? err.message : 'Could not open Docker Desktop.')
      })
      .finally(refresh)
  }, [api, refresh])

  return { readiness, downloadImages, startDocker, dockerStartError, refresh }
}
