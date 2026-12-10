import { useCallback, useEffect, useSyncExternalStore } from 'react'

export type ThemePreference = 'dark' | 'light' | 'system'
export type ResolvedTheme = 'dark' | 'light'

export const THEME_STORAGE_KEY = 'hex.theme'
const DARK_QUERY = '(prefers-color-scheme: dark)'

const listeners = new Set<() => void>()
const notify = () => listeners.forEach((listener) => listener())

function isPreference(value: unknown): value is ThemePreference {
  return value === 'dark' || value === 'light' || value === 'system'
}

/** The saved choice; dark when nothing is saved or the saved value is not one we know. */
export function readThemePreference(): ThemePreference {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY)
    return isPreference(stored) ? stored : 'dark'
  } catch {
    return 'dark'
  }
}

function systemPrefersDark(): boolean {
  if (typeof window.matchMedia !== 'function') return true
  return window.matchMedia(DARK_QUERY).matches
}

export function resolveTheme(preference: ThemePreference): ResolvedTheme {
  if (preference === 'system') return systemPrefersDark() ? 'dark' : 'light'
  return preference
}

/** Writes the theme onto <html> (data-theme), which the CSS tokens key off. Safe to call before
 * React renders, so the first paint is already in the right theme. */
export function applyTheme(preference: ThemePreference = readThemePreference()): ResolvedTheme {
  const resolved = resolveTheme(preference)
  document.documentElement.dataset.theme = resolved
  return resolved
}

export function setThemePreference(preference: ThemePreference): void {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, preference)
  } catch {
    // Storage can be blocked; the choice still applies for this session.
  }
  applyTheme(preference)
  notify()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export interface Theme {
  /** What the user chose: dark, light or follow the system. */
  preference: ThemePreference
  /** What is showing right now: dark or light. */
  resolved: ResolvedTheme
  setPreference: (preference: ThemePreference) => void
  /** Dark to light and light to dark; stores an explicit choice. */
  toggle: () => void
}

export function useTheme(): Theme {
  const preference = useSyncExternalStore(subscribe, readThemePreference)
  const resolved = useSyncExternalStore(subscribe, () => resolveTheme(readThemePreference()))

  // While following the system, react when the operating system switches.
  useEffect(() => {
    if (preference !== 'system' || typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(DARK_QUERY)
    const onChange = () => {
      applyTheme('system')
      notify()
    }
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [preference])

  const toggle = useCallback(() => {
    setThemePreference(resolveTheme(readThemePreference()) === 'dark' ? 'light' : 'dark')
  }, [])

  return { preference, resolved, setPreference: setThemePreference, toggle }
}
