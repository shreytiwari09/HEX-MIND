import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { StatusBar } from './StatusBar'

const HEALTH = { status: 'ok' as const, version: '0.1.0', db: 'ok' as const, providers: {} }

describe('StatusBar', () => {
  it('shows how long the backend has been up', () => {
    render(
      <StatusBar
        status={{ kind: 'connected', health: { ...HEALTH, started_at: '2026-12-09T09:00:00Z', uptime_s: 3723 } }}
        project={null}
        appUrl={null}
        onOpenPalette={() => {}}
      />
    )
    expect(screen.getByText('up 1h 2m')).toBeInTheDocument()
  })

  it('shows no uptime when the backend did not send one, or is not connected', () => {
    const { rerender } = render(
      <StatusBar status={{ kind: 'connected', health: HEALTH }} project={null} appUrl={null} onOpenPalette={() => {}} />
    )
    expect(screen.queryByText(/^up /)).toBeNull()
    rerender(<StatusBar status={{ kind: 'connecting' }} project={null} appUrl={null} onOpenPalette={() => {}} />)
    expect(screen.queryByText(/^up /)).toBeNull()
  })
})
