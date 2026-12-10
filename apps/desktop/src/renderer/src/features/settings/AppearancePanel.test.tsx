import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppearancePanel } from './AppearancePanel'

beforeEach(() => {
  window.localStorage.clear()
  document.documentElement.dataset.theme = 'dark'
  window.matchMedia = vi.fn().mockImplementation(() => ({
    matches: false,
    addEventListener: () => undefined,
    removeEventListener: () => undefined
  })) as unknown as typeof window.matchMedia
})

describe('AppearancePanel', () => {
  it('offers Dark, Light and Match system, with dark chosen by default', () => {
    render(<AppearancePanel />)
    expect(screen.getByRole('heading', { name: 'Appearance' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Dark' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Light' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: 'Match system' })).not.toBeChecked()
  })

  it('choosing Light applies and saves it', () => {
    render(<AppearancePanel />)
    fireEvent.click(screen.getByRole('radio', { name: 'Light' }))
    expect(screen.getByRole('radio', { name: 'Light' })).toBeChecked()
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(window.localStorage.getItem('hex.theme')).toBe('light')
  })

  it('choosing Match system saves "system" and shows the theme the system wants', () => {
    render(<AppearancePanel />)
    fireEvent.click(screen.getByRole('radio', { name: 'Match system' }))
    expect(window.localStorage.getItem('hex.theme')).toBe('system')
    expect(document.documentElement.dataset.theme).toBe('light')
  })
})
