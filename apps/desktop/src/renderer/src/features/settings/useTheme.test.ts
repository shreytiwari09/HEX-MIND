import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { applyTheme, readThemePreference, setThemePreference, THEME_STORAGE_KEY, useTheme } from './useTheme'

type Listener = () => void

/** A controllable stand-in for matchMedia('(prefers-color-scheme: dark)'). */
function mockSystem(initialDark: boolean) {
  let dark = initialDark
  const listeners = new Set<Listener>()
  window.matchMedia = vi.fn().mockImplementation(() => ({
    get matches() {
      return dark
    },
    addEventListener: (_: string, fn: Listener) => listeners.add(fn),
    removeEventListener: (_: string, fn: Listener) => listeners.delete(fn)
  })) as unknown as typeof window.matchMedia
  return {
    set(next: boolean) {
      dark = next
      listeners.forEach((fn) => fn())
    },
    listenerCount: () => listeners.size
  }
}

beforeEach(() => {
  window.localStorage.clear()
  delete document.documentElement.dataset.theme
  mockSystem(true)
})

afterEach(() => {
  window.localStorage.clear()
})

describe('theme preference', () => {
  it('is dark when nothing is stored', () => {
    expect(readThemePreference()).toBe('dark')
  })

  it('ignores a stored value it does not know', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'purple')
    expect(readThemePreference()).toBe('dark')
  })

  it('applyTheme writes the stored choice to the html element', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light')
    expect(applyTheme()).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('applyTheme defaults to dark', () => {
    applyTheme()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})

describe('useTheme', () => {
  it('starts as dark and reports it', () => {
    const { result } = renderHook(() => useTheme())
    expect(result.current.preference).toBe('dark')
    expect(result.current.resolved).toBe('dark')
  })

  it('reads the stored choice', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light')
    const { result } = renderHook(() => useTheme())
    expect(result.current.preference).toBe('light')
    expect(result.current.resolved).toBe('light')
  })

  it('stores a choice and writes it to the html element', () => {
    const { result } = renderHook(() => useTheme())
    act(() => result.current.setPreference('light'))
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(result.current.resolved).toBe('light')
  })

  it('toggle flips dark and light and stores an explicit choice', () => {
    const { result } = renderHook(() => useTheme())
    act(() => result.current.toggle())
    expect(result.current.preference).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    act(() => result.current.toggle())
    expect(result.current.preference).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('shares the choice between components', () => {
    const first = renderHook(() => useTheme())
    const second = renderHook(() => useTheme())
    act(() => first.result.current.setPreference('light'))
    expect(second.result.current.preference).toBe('light')
  })

  it('match system follows the operating system, and its changes', () => {
    const system = mockSystem(false)
    const { result } = renderHook(() => useTheme())
    act(() => result.current.setPreference('system'))
    expect(result.current.preference).toBe('system')
    expect(result.current.resolved).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')

    act(() => system.set(true))
    expect(result.current.resolved).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(result.current.preference).toBe('system')
  })

  it('stops listening to the system once a fixed theme is chosen', () => {
    const system = mockSystem(true)
    const { result } = renderHook(() => useTheme())
    act(() => result.current.setPreference('system'))
    expect(system.listenerCount()).toBe(1)
    act(() => result.current.setPreference('dark'))
    expect(system.listenerCount()).toBe(0)
  })

  it('setThemePreference works outside React', () => {
    setThemePreference('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })
})
