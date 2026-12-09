import { useCallback, useEffect, useRef, useState } from 'react'

import type { ApiClient, SystemReadiness } from '../../lib/api'

export interface SystemReadinessState {
  /** Null until the first answer (or when the backend cannot say). */
  readiness: SystemReadiness | null
  /** Download the sandbox images that are missing. */
  downloadImages: () => void
  refresh: () => void
}

const IDLE_POLL_MS = 15000
const PULL_POLL_MS = 2000

/** Docker, sandbox images and Git on this computer (PRD D92). Checks again while images download. */
export function useSystemReadiness(api: ApiClient, enabled: boolean): SystemReadinessState {
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null)
  const [tick, setTick] = useState(0)
  const pulling = useRef(false)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const run = async (): Promise<void> => {
      try {
        const next = await api.get<SystemReadiness>('/system/readiness')
        if (cancelled) return
        pulling.current = next.pull.state === 'pulling'
        setReadiness(next)
      } catch {
        if (cancelled) return
        setReadiness(null)
      }
      timer = setTimeout(run, pulling.current ? PULL_POLL_MS : IDLE_POLL_MS)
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

  return { readiness, downloadImages, refresh }
}
