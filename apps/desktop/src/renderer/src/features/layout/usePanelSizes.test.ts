import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { clampSizes, DEFAULT_SIZES, LAYOUT_STORAGE_KEY, usePanelSizes } from './usePanelSizes'

function setWindow(width: number, height: number) {
  Object.assign(window, { innerWidth: width, innerHeight: height })
}

beforeEach(() => {
  window.localStorage.clear()
  setWindow(1440, 900)
})

describe('clampSizes', () => {
  it('keeps sizes inside the limits', () => {
    const view = { width: 1600, height: 1000 }
    expect(clampSizes({ sidebar: 50, right: 50, bottom: 10 }, view)).toEqual({ sidebar: 180, right: 280, bottom: 120 })
    expect(clampSizes({ sidebar: 900, right: 900, bottom: 900 }, { width: 3000, height: 1000 })).toEqual({
      sidebar: 520,
      right: 720,
      bottom: 700
    })
  })

  it('leaves the editor column at least 320px', () => {
    const view = { width: 1000, height: 800 }
    const fitted = clampSizes({ sidebar: 520, right: 720, bottom: 220 }, view)
    expect(view.width - 48 - fitted.sidebar - fitted.right).toBeGreaterThanOrEqual(320)
    expect(fitted.sidebar).toBeGreaterThanOrEqual(180)
    expect(fitted.right).toBeGreaterThanOrEqual(280)
  })

  it('does not count the chat panel when it is hidden', () => {
    const view = { width: 1000, height: 800 }
    expect(clampSizes({ sidebar: 520, right: 380, bottom: 220 }, view, false).sidebar).toBe(520)
    expect(clampSizes({ sidebar: 520, right: 380, bottom: 220 }, view, true).sidebar).toBeLessThan(520)
  })
})

describe('usePanelSizes', () => {
  it('starts at the defaults', () => {
    const { result } = renderHook(() => usePanelSizes())
    expect(result.current.sizes).toEqual(DEFAULT_SIZES)
    expect(DEFAULT_SIZES).toEqual({ sidebar: 260, right: 380, bottom: 220 })
  })

  it('writes the sizes as CSS variables', () => {
    const { result } = renderHook(() => usePanelSizes())
    expect(result.current.style).toEqual({
      '--sidebar-width': '260px',
      '--rightpanel-width': '380px',
      '--bottompanel-height': '220px'
    })
  })

  it('clamps what it is given and saves it', () => {
    const { result } = renderHook(() => usePanelSizes())
    act(() => result.current.setSize('sidebar', 5000))
    expect(result.current.sizes.sidebar).toBe(520)
    act(() => result.current.setSize('right', 10))
    expect(result.current.sizes.right).toBe(280)
    act(() => result.current.setSize('bottom', 400))
    expect(result.current.sizes.bottom).toBe(400)
    expect(JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY)!)).toEqual({ sidebar: 520, right: 280, bottom: 400 })
  })

  it('the bottom panel can be at most 70% of the window height', () => {
    setWindow(1440, 600)
    const { result } = renderHook(() => usePanelSizes())
    act(() => result.current.setSize('bottom', 590))
    expect(result.current.sizes.bottom).toBe(420)
    expect(result.current.limits('bottom')).toEqual({ min: 120, max: 420 })
  })

  it('loads and clamps saved sizes', () => {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify({ sidebar: 300, right: 9999, bottom: 150 }))
    const { result } = renderHook(() => usePanelSizes())
    expect(result.current.sizes.sidebar).toBe(300)
    expect(result.current.sizes.right).toBe(720)
    expect(result.current.sizes.bottom).toBe(150)
  })

  it('falls back to defaults for saved junk', () => {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, '{not json')
    expect(renderHook(() => usePanelSizes()).result.current.sizes).toEqual(DEFAULT_SIZES)
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify({ sidebar: 'wide', right: null }))
    expect(renderHook(() => usePanelSizes()).result.current.sizes).toEqual(DEFAULT_SIZES)
  })

  it('resets one panel to its default and keeps the others', () => {
    const { result } = renderHook(() => usePanelSizes())
    act(() => result.current.setSize('sidebar', 400))
    act(() => result.current.setSize('right', 500))
    act(() => result.current.reset('sidebar'))
    expect(result.current.sizes).toEqual({ sidebar: 260, right: 500, bottom: 220 })
    expect(JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY)!).sidebar).toBe(260)
  })

  it('re-fits when the window shrinks, and remembers the wish when it grows again', () => {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify({ sidebar: 400, right: 600, bottom: 220 }))
    const { result } = renderHook(() => usePanelSizes())
    expect(result.current.sizes.sidebar + result.current.sizes.right).toBe(1000)

    act(() => {
      setWindow(1000, 800)
      window.dispatchEvent(new Event('resize'))
    })
    const { sidebar, right } = result.current.sizes
    expect(1000 - 48 - sidebar - right).toBeGreaterThanOrEqual(320)

    act(() => {
      setWindow(1600, 900)
      window.dispatchEvent(new Event('resize'))
    })
    expect(result.current.sizes.sidebar).toBe(400)
    expect(result.current.sizes.right).toBe(600)
  })

  it('keeps a hidden panel size for when it opens again', () => {
    const { result, rerender } = renderHook(({ open }) => usePanelSizes(open), { initialProps: { open: true } })
    act(() => result.current.setSize('right', 600))
    rerender({ open: false })
    expect(result.current.sizes.right).toBe(600)
    rerender({ open: true })
    expect(result.current.sizes.right).toBe(600)
  })
})
