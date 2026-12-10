import { useCallback, useEffect, useMemo, useState, type CSSProperties } from 'react'

export type PanelName = 'sidebar' | 'right' | 'bottom'
export type PanelSizes = Record<PanelName, number>

export const LAYOUT_STORAGE_KEY = 'hex.layout'
export const DEFAULT_SIZES: PanelSizes = { sidebar: 260, right: 380, bottom: 220 }

const SIDEBAR_MIN = 180
const SIDEBAR_MAX = 520
const RIGHT_MIN = 280
const RIGHT_MAX = 720
const BOTTOM_MIN = 120
const BOTTOM_MAX_SHARE = 0.7
/** The editor column never gets narrower than this. */
export const EDITOR_MIN_WIDTH = 320
const ACTIVITY_BAR_WIDTH = 48

export interface Viewport {
  width: number
  height: number
}

export interface Limits {
  min: number
  max: number
}

/** The allowed range of one panel, given the other panels and the window size. The minimum wins
 * when the window is too small for the maximum. */
export function limitsFor(panel: PanelName, sizes: PanelSizes, viewport: Viewport, rightOpen: boolean): Limits {
  if (panel === 'bottom') {
    return { min: BOTTOM_MIN, max: Math.max(BOTTOM_MIN, Math.floor(viewport.height * BOTTOM_MAX_SHARE)) }
  }
  const other = panel === 'sidebar' ? (rightOpen ? sizes.right : 0) : sizes.sidebar
  const room = viewport.width - ACTIVITY_BAR_WIDTH - other - EDITOR_MIN_WIDTH
  if (panel === 'sidebar') return { min: SIDEBAR_MIN, max: Math.max(SIDEBAR_MIN, Math.min(SIDEBAR_MAX, room)) }
  return { min: RIGHT_MIN, max: Math.max(RIGHT_MIN, Math.min(RIGHT_MAX, room)) }
}

function clamp(value: number, { min, max }: Limits): number {
  return Math.round(Math.min(max, Math.max(min, value)))
}

/** Fits wanted sizes into the window. Each size first goes inside its own fixed range; then the
 * sidebar gives way to the editor minimum before the right panel does, and the bottom panel is
 * limited by the window height. */
export function clampSizes(wanted: PanelSizes, viewport: Viewport, rightOpen = true): PanelSizes {
  const own: PanelSizes = {
    sidebar: clamp(wanted.sidebar, { min: SIDEBAR_MIN, max: SIDEBAR_MAX }),
    right: clamp(wanted.right, { min: RIGHT_MIN, max: RIGHT_MAX }),
    bottom: wanted.bottom
  }
  const sidebar = clamp(own.sidebar, limitsFor('sidebar', own, viewport, rightOpen))
  const right = clamp(own.right, limitsFor('right', { ...own, sidebar }, viewport, rightOpen))
  const bottom = clamp(own.bottom, limitsFor('bottom', own, viewport, rightOpen))
  return { sidebar, right, bottom }
}

function readStored(): PanelSizes {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? 'null') as Partial<PanelSizes> | null
    const pick = (panel: PanelName) => {
      const value = parsed?.[panel]
      return typeof value === 'number' && Number.isFinite(value) ? value : DEFAULT_SIZES[panel]
    }
    return { sidebar: pick('sidebar'), right: pick('right'), bottom: pick('bottom') }
  } catch {
    return { ...DEFAULT_SIZES }
  }
}

function currentViewport(): Viewport {
  return { width: window.innerWidth, height: window.innerHeight }
}

export interface PanelLayout {
  /** The sizes in use now, already fitted to the window. */
  sizes: PanelSizes
  limits: (panel: PanelName) => Limits
  setSize: (panel: PanelName, value: number) => void
  reset: (panel: PanelName) => void
  /** CSS variables for the shell grid; set them on the `.app` element. */
  style: CSSProperties
}

/** Sidebar width, chat panel width and bottom panel height, dragged by the user and kept in
 * localStorage. The saved numbers are what the user asked for; what shows is fitted to the window,
 * so a small window does not forget a wide layout. Hidden panels keep their size. */
export function usePanelSizes(rightOpen = true): PanelLayout {
  const [wanted, setWanted] = useState<PanelSizes>(readStored)
  const [viewport, setViewport] = useState<Viewport>(currentViewport)

  useEffect(() => {
    const onResize = () => setViewport(currentViewport())
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  const sizes = useMemo(() => clampSizes(wanted, viewport, rightOpen), [wanted, viewport, rightOpen])

  const save = useCallback((next: PanelSizes) => {
    try {
      window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(next))
    } catch {
      // Storage can be blocked; the layout still works for this session.
    }
  }, [])

  const limits = useCallback(
    (panel: PanelName) => limitsFor(panel, sizes, viewport, rightOpen),
    [sizes, viewport, rightOpen]
  )

  const setSize = useCallback(
    (panel: PanelName, value: number) => {
      // Start from what is showing, so one drag does not also move the other panels back.
      const next = { ...sizes, [panel]: clamp(value, limitsFor(panel, sizes, viewport, rightOpen)) }
      setWanted(next)
      save(next)
    },
    [sizes, viewport, rightOpen, save]
  )

  const reset = useCallback(
    (panel: PanelName) => {
      const next = { ...sizes, [panel]: clamp(DEFAULT_SIZES[panel], limitsFor(panel, sizes, viewport, rightOpen)) }
      setWanted(next)
      save(next)
    },
    [sizes, viewport, rightOpen, save]
  )

  const style = useMemo(
    () =>
      ({
        '--sidebar-width': `${sizes.sidebar}px`,
        '--rightpanel-width': `${sizes.right}px`,
        '--bottompanel-height': `${sizes.bottom}px`
      }) as CSSProperties,
    [sizes]
  )

  return { sizes, limits, setSize, reset, style }
}
