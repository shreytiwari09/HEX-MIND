import { act, fireEvent, render, screen, within } from '@testing-library/react'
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
  docker_installed: true,
  docker_error: null,
  git: true,
  images: { 'node:22-alpine': true, 'python:3.11-slim': true },
  pull: { state: 'idle', image: null, message: null }
}

function show(readiness: Partial<SystemReadiness>, mac = false) {
  const system: SystemReadinessState = {
    readiness: { ...base, ...readiness },
    downloadImages: vi.fn(),
    startDocker: vi.fn(),
    dockerStartError: null,
    refresh: vi.fn()
  }
  render(<Welcome status={connected} workspace={workspace} system={system} mac={mac} />)
  // The Readiness list at the bottom; the setup section above repeats some of the words.
  const list = () => screen.getByRole('region', { name: 'Readiness' })
  const row = (label: string) => within(list()).getByText(label).closest('.readiness__row') as HTMLElement
  return { system, row, list }
}

describe('Welcome readiness: Docker, sandbox images, Git', () => {
  it('shows everything ready', () => {
    const { row, list } = show({})
    expect(within(row('Docker')).getByText('Running')).toBeInTheDocument()
    expect(within(row('Sandbox images')).getByText('Downloaded')).toBeInTheDocument()
    expect(within(row('Git')).getByText('Installed')).toBeInTheDocument()
    expect(within(list()).queryByRole('button', { name: 'Download sandbox images' })).not.toBeInTheDocument()
  })

  it('offers to download missing images and calls the backend through the button', () => {
    const { system, row, list } = show({ images: { 'node:22-alpine': true, 'python:3.11-slim': false } })
    expect(within(row('Sandbox images')).getByText(/1 of 2 to download/)).toBeInTheDocument()

    fireEvent.click(within(list()).getByRole('button', { name: 'Download sandbox images' }))
    expect(system.downloadImages).toHaveBeenCalledOnce()
  })

  it('shows progress while downloading, without the button', () => {
    const { row, list } = show({
      images: { 'node:22-alpine': true, 'python:3.11-slim': false },
      pull: { state: 'pulling', image: 'python:3.11-slim', message: null }
    })
    expect(within(row('Sandbox images')).getByText(/Downloading python:3\.11-slim…/)).toBeInTheDocument()
    expect(within(list()).queryByRole('button', { name: 'Download sandbox images' })).not.toBeInTheDocument()
  })

  it('shows a failed download with the message and a retry button', () => {
    const { list } = show({
      images: { 'node:22-alpine': false, 'python:3.11-slim': false },
      pull: { state: 'failed', image: 'node:22-alpine', message: 'network unreachable' }
    })
    expect(screen.getByRole('alert')).toHaveTextContent('network unreachable')
    expect(within(list()).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('says Docker is not running and offers no download then; Git missing is shown', () => {
    const { row, list } = show({
      docker: false,
      docker_error: 'docker daemon not reachable',
      git: false,
      images: { 'node:22-alpine': false, 'python:3.11-slim': false }
    })
    expect(within(row('Docker')).getByText('Installed, not running')).toBeInTheDocument()
    expect(within(row('Sandbox images')).getByText('Needs Docker')).toBeInTheDocument()
    expect(within(row('Git')).getByText('Not installed')).toBeInTheDocument()
    expect(within(list()).queryByRole('button', { name: /sandbox images/ })).not.toBeInTheDocument()
  })
})

describe('Welcome: Docker row in the readiness list', () => {
  it('says Not installed when Docker Desktop is not on this computer', () => {
    const { row } = show({ docker: false, docker_installed: false })
    expect(within(row('Docker')).getByText('Not installed')).toBeInTheDocument()
  })
})

describe('Welcome: Set up this computer', () => {
  const setup = () => screen.queryByRole('region', { name: 'Set up this computer' })

  it('is hidden when everything is ready', () => {
    show({})
    expect(setup()).not.toBeInTheDocument()
  })

  it('comes before Get started and links to Docker Desktop when it is not installed', () => {
    show({ docker: false, docker_installed: false })
    const section = setup()!
    expect(section).toBeInTheDocument()
    expect(section.compareDocumentPosition(screen.getByRole('region', { name: 'Get started' }))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING
    )
    const link = within(section).getByRole('link', { name: 'Get Docker Desktop' })
    expect(link).toHaveAttribute('href', 'https://www.docker.com/products/docker-desktop/')
    expect(link).toHaveAttribute('target', '_blank')
    expect(within(section).getByText(/Install Docker Desktop, open it/)).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'Open Docker Desktop' })).not.toBeInTheDocument()
    expect(within(section).queryByRole('link', { name: 'Get Git' })).not.toBeInTheDocument()
  })

  it('offers a button instead of the link when Docker Desktop is installed but not running', () => {
    const { system } = show({ docker: false })
    const section = setup()!
    expect(within(section).queryByRole('link', { name: 'Get Docker Desktop' })).not.toBeInTheDocument()
    expect(within(section).getByText(/Installed, but not running\. Open it and wait/)).toBeInTheDocument()

    fireEvent.click(within(section).getByRole('button', { name: 'Open Docker Desktop' }))
    expect(system.startDocker).toHaveBeenCalledOnce()
    const starting = within(section).getByRole('button', { name: 'Starting Docker Desktop…' })
    expect(starting).toBeDisabled()
  })

  it('lets the user try again after a minute of waiting', () => {
    vi.useFakeTimers()
    try {
      show({ docker: false })
      const section = setup()!
      fireEvent.click(within(section).getByRole('button', { name: 'Open Docker Desktop' }))
      act(() => {
        vi.advanceTimersByTime(59999)
      })
      expect(within(section).getByRole('button', { name: 'Starting Docker Desktop…' })).toBeDisabled()
      act(() => {
        vi.advanceTimersByTime(1)
      })
      expect(within(section).getByRole('button', { name: 'Open Docker Desktop' })).toBeEnabled()
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows the images row as waiting while Docker is not running', () => {
    show({ docker: false, images: { 'node:22-alpine': false, 'python:3.11-slim': false } })
    const section = setup()!
    expect(within(section).getByText('After Docker is running.')).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'Download sandbox images' })).toBeDisabled()
  })

  it('offers the image download once Docker runs, and shows a failure with Try again', () => {
    const { system } = show({
      images: { 'node:22-alpine': true, 'python:3.11-slim': false },
      pull: { state: 'failed', image: 'python:3.11-slim', message: 'network unreachable' }
    })
    const section = setup()!
    expect(within(section).getByText(/Download failed: network unreachable/)).toBeInTheDocument()
    fireEvent.click(within(section).getByRole('button', { name: 'Try again' }))
    expect(system.downloadImages).toHaveBeenCalledOnce()
  })

  it('tells macOS users to run xcode-select when Git is missing', () => {
    show({ git: false }, true)
    const section = setup()!
    expect(within(section).getByText(/xcode-select --install/)).toBeInTheDocument()
    expect(within(section).getByRole('link', { name: 'Get Git' })).toHaveAttribute('href', 'https://git-scm.com/downloads')
  })

  it('tells other users to install Git for Windows', () => {
    show({ git: false }, false)
    const section = setup()!
    expect(within(section).getByText(/Install Git for Windows/)).toBeInTheDocument()
    expect(within(section).queryByText(/xcode-select/)).not.toBeInTheDocument()
  })

  it('Check again asks for a new answer', () => {
    const { system } = show({ docker: false })
    fireEvent.click(within(setup()!).getByRole('button', { name: 'Check again' }))
    expect(system.refresh).toHaveBeenCalledOnce()
  })
})
