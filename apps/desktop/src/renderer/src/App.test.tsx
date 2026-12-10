import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ApiClient, MessageExchange, Project } from './lib/api'
import type { BackendStatus } from './hooks/useBackendHealth'

const HEALTH = { status: 'ok' as const, version: '0.1.0', db: 'ok' as const, providers: {} }

const state = vi.hoisted(() => ({
  status: { kind: 'connected' } as unknown,
  project: null as unknown,
  send: vi.fn()
}))

vi.mock('./lib/backend', () => ({
  useBackend: () => ({
    config: { url: 'http://x', token: 't' },
    api: { get: () => Promise.reject(new Error('offline')), post: vi.fn(), put: vi.fn(), delete: vi.fn() } as unknown as ApiClient
  })
}))
vi.mock('./hooks/useBackendHealth', () => ({
  useBackendHealth: () => ({ status: state.status as BackendStatus, retry: vi.fn() })
}))
vi.mock('./features/workspace/useWorkspace', () => ({
  useWorkspace: () => ({
    project: state.project as Project | null,
    recent: [],
    error: null,
    pickAndOpen: vi.fn(),
    open: vi.fn(),
    initGit: vi.fn()
  })
}))
vi.mock('./features/chat/useChat', () => ({
  useChat: () => ({
    conversations: [],
    active: null,
    messages: [],
    pending: null,
    error: null,
    select: vi.fn(),
    startNew: vi.fn(),
    send: state.send
  })
}))
vi.mock('./features/editor/monaco', () => ({ disposeModel: vi.fn() }))
vi.mock('./features/editor/EditorArea', () => ({ EditorArea: () => null }))
vi.mock('./features/workspace/useSystemReadiness', () => ({
  useSystemReadiness: () => ({ readiness: null, downloadImages: vi.fn(), startDocker: vi.fn(), dockerStartError: null, refresh: vi.fn() })
}))
vi.mock('./features/agents/useTeam', () => ({
  useTeam: () => ({ personas: [], skills: { skills: [], problems: {} }, loaded: true, error: null, reload: vi.fn() })
}))
vi.mock('./features/plugins/usePlugins', () => ({
  usePlugins: () => ({ plugins: [], loaded: true, error: null, reload: vi.fn() })
}))

import { App } from './App'
import { ToastProvider } from './components/Toasts'

const PROJECT: Project = {
  id: 'p1',
  name: 'demo-calc',
  workspace_path: '/tmp/demo-calc',
  git_enabled: true,
  created_at: '',
  updated_at: ''
}

function renderApp() {
  return render(
    <ToastProvider>
      <App />
    </ToastProvider>
  )
}

const app = () => document.querySelector('.app') as HTMLElement

beforeEach(() => {
  state.status = { kind: 'connected', health: HEALTH }
  state.project = null
  state.send = vi.fn()
  window.localStorage.clear()
})

describe('bottom panel', () => {
  it('is closed by default, with or without a workspace', () => {
    renderApp()
    expect(app()).toHaveAttribute('data-bottom', 'false')
    expect(screen.queryByRole('region', { name: 'Panels' })).toBeNull()
  })

  it('stays closed after a workspace opens', () => {
    state.project = PROJECT
    renderApp()
    expect(app()).toHaveAttribute('data-bottom', 'false')
  })

  it('the top-bar toggle opens and closes it', () => {
    state.project = PROJECT
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Toggle bottom panel' }))
    expect(app()).toHaveAttribute('data-bottom', 'true')
    expect(screen.getByRole('region', { name: 'Panels' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Toggle bottom panel' }))
    expect(app()).toHaveAttribute('data-bottom', 'false')
  })

  it('opens by itself when a chat run starts, on Agent Events', async () => {
    state.project = PROJECT
    const exchange = { run_id: 'r1' } as MessageExchange
    state.send = vi.fn().mockResolvedValue(exchange)
    renderApp()
    fireEvent.change(screen.getByRole('textbox', { name: 'Message' }), { target: { value: 'add a button' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /send/i }))
    })
    expect(state.send).toHaveBeenCalled()
    expect(app()).toHaveAttribute('data-bottom', 'true')
    expect(screen.getByRole('tab', { name: 'Agent Events' })).toHaveAttribute('aria-selected', 'true')
  })

  it('does not open for a chat answer that starts no run', async () => {
    state.project = PROJECT
    state.send = vi.fn().mockResolvedValue({ run_id: null } as MessageExchange)
    renderApp()
    fireEvent.change(screen.getByRole('textbox', { name: 'Message' }), { target: { value: 'what is this' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /send/i }))
    })
    expect(app()).toHaveAttribute('data-bottom', 'false')
  })

  it('a run does not reopen it after the user closed it', async () => {
    state.project = PROJECT
    state.send = vi.fn().mockResolvedValue({ run_id: 'r1' } as MessageExchange)
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Toggle bottom panel' }))
    fireEvent.click(screen.getByRole('button', { name: 'Toggle bottom panel' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Message' }), { target: { value: 'add a button' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /send/i }))
    })
    expect(app()).toHaveAttribute('data-bottom', 'false')
  })
})

describe('backend pill', () => {
  it('is not in the top bar while connected', () => {
    renderApp()
    expect(screen.queryByText('Backend connected')).toBeNull()
    expect(document.querySelector('.topbar .status-pill')).toBeNull()
  })

  it.each<BackendStatus>([{ kind: 'connecting' }, { kind: 'unreachable', error: 'down' }])('shows for %o', (status) => {
    state.status = status
    renderApp()
    expect(document.querySelector('.topbar .status-pill')).not.toBeNull()
  })

  it('offers Retry when unreachable', () => {
    state.status = { kind: 'unreachable', error: 'down' }
    renderApp()
    expect(screen.getByRole('button', { name: 'Retry backend connection' })).toBeInTheDocument()
  })
})

describe('sidebar toggle', () => {
  it('hides and shows the sidebar with the top-bar button, keeping the stored width', () => {
    renderApp()
    const toggle = screen.getByRole('button', { name: 'Toggle sidebar' })
    expect(app()).toHaveAttribute('data-sidebar', 'true')
    expect(toggle).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(toggle)
    expect(app()).toHaveAttribute('data-sidebar', 'false')
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    expect(screen.queryByRole('separator', { name: 'Resize sidebar' })).toBeNull()
    expect(app().style.getPropertyValue('--sidebar-width')).toMatch(/px$/)
    fireEvent.click(toggle)
    expect(app()).toHaveAttribute('data-sidebar', 'true')
    expect(screen.getByRole('separator', { name: 'Resize sidebar' })).toBeInTheDocument()
  })

  it('toggles with Ctrl+B or Cmd+B', () => {
    renderApp()
    fireEvent.keyDown(window, { key: 'b', ctrlKey: true, metaKey: true })
    expect(app()).toHaveAttribute('data-sidebar', 'false')
    fireEvent.keyDown(window, { key: 'b', ctrlKey: true, metaKey: true })
    expect(app()).toHaveAttribute('data-sidebar', 'true')
  })

  it('has a palette command', () => {
    renderApp()
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true, metaKey: true })
    fireEvent.click(screen.getByText('Toggle sidebar', { selector: '.palette__title' }))
    expect(app()).toHaveAttribute('data-sidebar', 'false')
  })
})

describe('activity bar', () => {
  it('pins Settings after a flexible spacer, below the other views', () => {
    renderApp()
    const bar = screen.getByRole('navigation', { name: 'Views' })
    const children = Array.from(bar.children)
    const settings = screen.getByRole('button', { name: 'Settings' })
    expect(children[children.length - 1]).toBe(settings)
    expect(children[children.length - 2]).toHaveClass('activitybar__spacer')
  })
})

describe('Missions and Agents canvases', () => {
  it('Missions canvas offers New mission when a workspace is open, and it opens the form', () => {
    state.project = PROJECT
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Missions' }))
    const canvas = document.querySelector('main.editor') as HTMLElement
    expect(canvas).toHaveTextContent('Pick a mission, or start a new one')
    const action = canvas.querySelector('.empty-state__action') as HTMLButtonElement
    expect(action).toHaveTextContent('New mission')
    expect(action).toHaveClass('button--primary')
    fireEvent.click(action)
    expect(canvas.querySelector('.empty-state')).toBeNull()
  })

  it('Missions canvas keeps Open folder when no workspace is open', () => {
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Missions' }))
    const canvas = document.querySelector('main.editor') as HTMLElement
    expect(canvas).toHaveTextContent('Open a workspace to start a mission')
    expect(canvas.querySelector('.empty-state__action')).toHaveTextContent('Open folder')
  })

  it('Agents canvas offers New persona', () => {
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Agents' }))
    const canvas = document.querySelector('main.editor') as HTMLElement
    const action = canvas.querySelector('.empty-state__action') as HTMLButtonElement
    expect(action).toHaveTextContent('New persona')
    fireEvent.click(action)
    expect(canvas.querySelector('.empty-state')).toBeNull()
  })
})

describe('Open folder lives on Welcome', () => {
  it('Explorer and Chat no-workspace states have no Open folder button', () => {
    renderApp()
    const sidebar = document.querySelector('.sidebar') as HTMLElement
    expect(sidebar).toHaveTextContent('No workspace open')
    expect(sidebar.querySelector('.empty-state__action')).toBeNull()
    const chat = document.querySelector('.rightpanel') as HTMLElement
    expect(chat).toHaveTextContent('Chat is unavailable')
    expect(chat.querySelector('.empty-state__action')).toBeNull()
    // Welcome has its hero button (and the Get started step).
    expect(screen.getAllByRole('button', { name: /Open folder/ }).length).toBeGreaterThan(0)
  })
})

describe('Settings view', () => {
  it('shows a section nav in the sidebar and switches the canvas', async () => {
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    expect(nav).toHaveTextContent('Appearance')
    expect(nav).toHaveTextContent('Web search')
    expect(nav).toHaveTextContent('Notifications')
    expect(nav).toHaveTextContent('Fallback models')
    expect(nav).not.toHaveTextContent('Privacy')
    expect(screen.getByRole('region', { name: 'Appearance' })).toBeInTheDocument()
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    })
    expect(screen.getByRole('region', { name: 'Notifications' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Notifications' })).toHaveAttribute('aria-current', 'true')
  })

  it('adds Privacy and Memory with a project open', () => {
    state.project = PROJECT
    renderApp()
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    expect(nav).toHaveTextContent('Privacy')
    expect(nav).toHaveTextContent('Memory')
  })
})
