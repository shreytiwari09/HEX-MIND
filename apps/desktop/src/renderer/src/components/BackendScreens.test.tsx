import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { BackendConfig, BackendStatus, HexApi } from '../../../preload/api'
import { BackendProvider, useBackend } from '../lib/backend'

function Probe() {
  const { config } = useBackend()
  return <p>app on {config.url}</p>
}

let push: (status: BackendStatus) => void
let hex: HexApi
let config: BackendConfig

beforeEach(() => {
  config = { url: 'http://127.0.0.1:51001', token: 'token-one' }
  hex = {
    getBackend: vi.fn(async () => config),
    appInfo: vi.fn(),
    pickWorkspace: vi.fn(),
    onBackendStatus: vi.fn((callback) => {
      push = callback
      return () => undefined
    }),
    restartBackend: vi.fn(async () => undefined)
  } as unknown as HexApi
  window.hex = hex
})

afterEach(() => {
  vi.restoreAllMocks()
})

const status = (phase: BackendStatus['phase'], extra: Partial<BackendStatus> = {}): BackendStatus => ({
  phase,
  reason: null,
  logTail: [],
  ...extra
})

describe('BackendProvider', () => {
  it('shows the starting screen until the backend is ready, then the app', async () => {
    render(
      <BackendProvider>
        <Probe />
      </BackendProvider>
    )
    act(() => push(status('starting')))
    expect(screen.getByText('Starting H.E.X…')).toBeInTheDocument()
    expect(screen.queryByText(/app on/)).not.toBeInTheDocument()

    await act(async () => push(status('ready')))

    expect(await screen.findByText('app on http://127.0.0.1:51001')).toBeInTheDocument()
    expect(screen.queryByText('Starting H.E.X…')).not.toBeInTheDocument()
  })

  it('shows the reason and the log when it failed, and Restart asks main to restart', async () => {
    render(
      <BackendProvider>
        <Probe />
      </BackendProvider>
    )
    act(() =>
      push(status('failed', { reason: 'The backend stopped before it was ready (exit code 1).', logTail: ['Traceback', 'ValueError: bad'] }))
    )

    expect(screen.getByRole('alert')).toHaveTextContent('The backend stopped before it was ready (exit code 1).')
    const log = screen.getByLabelText('Backend log')
    expect(log).toHaveTextContent('ValueError: bad')
    expect(log.tagName).toBe('PRE')

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Restart' }))
    })
    expect(hex.restartBackend).toHaveBeenCalledOnce()
  })

  it('reads the new url and token again after a restart', async () => {
    render(
      <BackendProvider>
        <Probe />
      </BackendProvider>
    )
    await act(async () => push(status('ready')))
    expect(await screen.findByText('app on http://127.0.0.1:51001')).toBeInTheDocument()

    act(() => push(status('starting')))
    expect(screen.getByText('Starting H.E.X…')).toBeInTheDocument()
    config = { url: 'http://127.0.0.1:51002', token: 'token-two' }
    await act(async () => push(status('ready')))

    expect(await screen.findByText('app on http://127.0.0.1:51002')).toBeInTheDocument()
  })

  it('shows nothing before the first status arrives', () => {
    const { container } = render(
      <BackendProvider>
        <Probe />
      </BackendProvider>
    )
    expect(container).toBeEmptyDOMElement()
  })
})
