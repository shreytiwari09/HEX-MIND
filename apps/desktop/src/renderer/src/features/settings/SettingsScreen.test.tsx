import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { ApiClient } from '../../lib/api'
import { SettingsNav, SettingsScreen, settingsSections } from './SettingsScreen'

function fakeApi(): ApiClient {
  return {
    get: vi.fn().mockImplementation((path: string) => {
      if (path === '/providers') return Promise.resolve({ order: ['groq'], order_by_complexity: {}, providers: {} })
      return Promise.resolve({ provider: 'tavily', configured: false, source: null })
    }),
    post: vi.fn(),
    put: vi.fn()
  } as unknown as ApiClient
}

describe('SettingsNav', () => {
  it('lists the sections without Privacy and Memory when no project is open', () => {
    render(<SettingsNav hasProject={false} current="appearance" onSelect={() => {}} />)
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    const labels = Array.from(nav.querySelectorAll('button')).map((b) => b.textContent)
    expect(labels).toEqual(['Appearance', 'Fallback models', 'Web search', 'Notifications'])
  })

  it('adds Privacy and Memory when a project is open', () => {
    expect(settingsSections(true).map((s) => s.label)).toEqual([
      'Appearance',
      'Fallback models',
      'Privacy',
      'Memory',
      'Web search',
      'Notifications'
    ])
  })

  it('marks the current section and reports a click', () => {
    const onSelect = vi.fn()
    render(<SettingsNav hasProject current="fallback" onSelect={onSelect} />)
    expect(screen.getByRole('button', { name: 'Fallback models' })).toHaveAttribute('aria-current', 'true')
    expect(screen.getByRole('button', { name: 'Appearance' })).not.toHaveAttribute('aria-current')
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    expect(onSelect).toHaveBeenCalledWith('notifications')
  })
})

describe('SettingsScreen', () => {
  it('shows only the chosen section', async () => {
    render(
      <SettingsScreen api={fakeApi()} section="fallback" project={null} onOpenModels={() => {}} onNotificationsChange={() => {}} />
    )
    expect(await screen.findByRole('region', { name: 'Fallback models' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Appearance' })).toBeNull()
  })

  it('falls back to Appearance for a project section when no project is open', () => {
    render(
      <SettingsScreen api={fakeApi()} section="privacy" project={null} onOpenModels={() => {}} onNotificationsChange={() => {}} />
    )
    expect(screen.getByRole('region', { name: 'Appearance' })).toBeInTheDocument()
  })
})
