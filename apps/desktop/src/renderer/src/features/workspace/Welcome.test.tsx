import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { SystemReadiness } from '../../lib/api'
import { Welcome } from './Welcome'
import type { SystemReadinessState } from './useSystemReadiness'
import type { Workspace } from './useWorkspace'

const workspace = { project: null, recent: [], error: null, pickAndOpen: vi.fn(), open: vi.fn() } as unknown as Workspace
const connected = {
  kind: 'connected',
  health: { status: 'ok', version: '0.1.0', db: 'ok', providers: {} }
} as const

const base: SystemReadiness = {
  docker: true,
  docker_error: null,
  git: true,
  images: { 'node:22-alpine': true, 'python:3.11-slim': true },
  pull: { state: 'idle', image: null, message: null }
}

function show(readiness: Partial<SystemReadiness>) {
  const system: SystemReadinessState = {
    readiness: { ...base, ...readiness },
    downloadImages: vi.fn(),
    refresh: vi.fn()
  }
  render(<Welcome status={connected} workspace={workspace} system={system} />)
  return { system, row: (label: string) => screen.getByText(label).closest('.readiness__row') as HTMLElement }
}

describe('Welcome readiness: Docker, sandbox images, Git', () => {
  it('shows everything ready', () => {
    const { row } = show({})
    expect(within(row('Docker')).getByText('Running')).toBeInTheDocument()
    expect(within(row('Sandbox images')).getByText('Downloaded')).toBeInTheDocument()
    expect(within(row('Git')).getByText('Installed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Download sandbox images' })).not.toBeInTheDocument()
  })

  it('offers to download missing images and calls the backend through the button', () => {
    const { system, row } = show({ images: { 'node:22-alpine': true, 'python:3.11-slim': false } })
    expect(within(row('Sandbox images')).getByText(/1 of 2 to download/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Download sandbox images' }))
    expect(system.downloadImages).toHaveBeenCalledOnce()
  })

  it('shows progress while downloading, without the button', () => {
    const { row } = show({
      images: { 'node:22-alpine': true, 'python:3.11-slim': false },
      pull: { state: 'pulling', image: 'python:3.11-slim', message: null }
    })
    expect(within(row('Sandbox images')).getByText(/Downloading python:3\.11-slim…/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Download sandbox images' })).not.toBeInTheDocument()
  })

  it('shows a failed download with the message and a retry button', () => {
    show({
      images: { 'node:22-alpine': false, 'python:3.11-slim': false },
      pull: { state: 'failed', image: 'node:22-alpine', message: 'network unreachable' }
    })
    expect(screen.getByRole('alert')).toHaveTextContent('network unreachable')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('says Docker is not running and offers no download then; Git missing is shown', () => {
    const { row } = show({
      docker: false,
      docker_error: 'docker daemon not reachable',
      git: false,
      images: { 'node:22-alpine': false, 'python:3.11-slim': false }
    })
    expect(within(row('Docker')).getByText('Not running')).toBeInTheDocument()
    expect(within(row('Sandbox images')).getByText('Needs Docker')).toBeInTheDocument()
    expect(within(row('Git')).getByText('Not installed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /sandbox images/ })).not.toBeInTheDocument()
  })
})
