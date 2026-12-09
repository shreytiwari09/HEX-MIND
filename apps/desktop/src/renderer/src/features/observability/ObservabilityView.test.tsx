import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { AgentEvent } from '../../generated/events'
import type { ApiClient, Task } from '../../lib/api'
import { ObservabilityView } from './ObservabilityView'

const TASKS: Task[] = [
  {
    id: 't1',
    run_id: 'r1',
    title: 'Todo model',
    description: '',
    acceptance_criteria: [],
    target_files: ['src/todos.js'],
    status: 'completed',
    complexity: 'low',
    priority: 0,
    claimed_by: 'coder_01',
    claimed_at: null,
    lease_expires_at: null,
    attempts: 1,
    max_attempts: 3,
    created_at: '',
    updated_at: '',
    depends_on: []
  },
  {
    id: 't2',
    run_id: 'r1',
    title: 'Filter helper',
    description: '',
    acceptance_criteria: [],
    target_files: [],
    status: 'running',
    complexity: 'low',
    priority: 0,
    claimed_by: 'coder_02',
    claimed_at: null,
    lease_expires_at: new Date(Date.now() + 120_000).toISOString(),
    attempts: 1,
    max_attempts: 3,
    created_at: '',
    updated_at: '',
    depends_on: ['t1']
  }
]

const base = { schema_version: 10 as const, run_id: 'r1', ts: '2026-11-02T10:00:00Z', agent_id: null, task_id: null }
const EVENTS: AgentEvent[] = [
  { ...base, event_id: 'e1', seq: 1, type: 'agent_started', payload: { agent: 'reviewer', framework: 'adk', kind: 'llm', parent: null } },
  { ...base, event_id: 'e2', seq: 2, type: 'callback_fired', payload: { framework: 'adk', hook: 'after_model_callback', agent: 'reviewer', detail: 'groq/m' } },
  { ...base, event_id: 'e3', seq: 3, type: 'agent_started', payload: { agent: 'coder_02', framework: 'crewai', kind: 'crew', parent: 'coder' } },
  { ...base, event_id: 'e4', seq: 4, type: 'schema_validated', payload: { agent: 'reviewer', schema_name: 'ReviewResult', status: 'fallback', errors: ['provider error: quota'] } },
  { ...base, event_id: 'e5', seq: 5, type: 'agent_started', payload: { agent: 'backend_01', framework: 'langgraph', kind: 'agent', parent: 'mission_runner' } },
  { ...base, event_id: 'e6', seq: 6, type: 'callback_fired', payload: { framework: 'langgraph', hook: 'model_start', agent: 'backend_01', detail: 'groq/m' } }
]

function api(): ApiClient {
  return {
    get: vi.fn(async (path: string) => {
      if (path === '/tasks') return TASKS
      if (path === '/runs/r1/events') return EVENTS
      return { id: 'r1', title: 'Build todo', status: 'executing', strategy: 'plan_execute_review', last_event_seq: 4 }
    }),
    post: vi.fn(),
    put: vi.fn()
  } as unknown as ApiClient
}

describe('ObservabilityView', () => {
  it('shows the live Blackboard with workers, leases and dependencies', async () => {
    render(<ObservabilityView api={api()} runId="r1" />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Blackboard' })) // shown because this run has tasks
    expect(await screen.findByText('Filter helper')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Running' })).toHaveTextContent('coder_02')
    expect(screen.getByRole('region', { name: 'Completed' })).toHaveTextContent('Todo model')
    expect(screen.getByText(/^lease \d:\d\d$/)).toBeInTheDocument()
    expect(screen.getByText('waits for Todo model')).toBeInTheDocument()
  })

  it('switches to callbacks, agents and schema checks', async () => {
    render(<ObservabilityView api={api()} runId="r1" />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Blackboard' }))
    await screen.findByText('Filter helper')
    fireEvent.click(screen.getByLabelText('Developer details'))

    fireEvent.click(screen.getByRole('tab', { name: 'Callbacks' }))
    expect(await screen.findByText('after_model_callback')).toBeInTheDocument()
    expect(screen.getAllByText('ADK').length).toBeGreaterThan(0)
    expect(screen.getAllByText('CrewAI').length).toBeGreaterThan(0) // an older run still shows its CrewAI callbacks
    expect(screen.getByRole('option', { name: 'LangGraph' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'CrewAI (older runs)' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Agents' }))
    expect(screen.getByRole('list', { name: 'Agents' })).toHaveTextContent('reviewer')
    expect(screen.getByText('coder_02')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Schema checks' }))
    expect(screen.getByText('provider error: quota')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Topology' }))
    expect(screen.getByRole('tree', { name: 'Agent topology' })).toHaveTextContent('reviewer')
    expect(screen.getByText(/LangGraph graphs orchestrate/)).toBeInTheDocument()
  })

  it('has no A2A or Messages tab, and lists LangGraph agents with their model hooks', async () => {
    render(<ObservabilityView api={api()} runId="r1" />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Blackboard' }))
    await screen.findByText('Filter helper')
    fireEvent.click(screen.getByLabelText('Developer details'))
    expect(screen.queryByRole('tab', { name: 'A2A' })).toBeNull()
    expect(screen.queryByRole('tab', { name: 'Messages' })).toBeNull()

    fireEvent.click(screen.getByRole('tab', { name: 'Callbacks' }))
    expect(await screen.findByText('model_start')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Topology' }))
    const tree = screen.getByRole('tree', { name: 'Agent topology' })
    expect(tree).toHaveTextContent('backend_01')
    expect(tree).toHaveTextContent('LangGraph agent')
    expect(tree).toHaveTextContent('CrewAI crew (older runs)')
  })

  it('offers CrewAI and ADK filters only for runs that recorded them', async () => {
    const current = {
      get: vi.fn(async (path: string) =>
        path === '/tasks' ? [] : path === '/runs/r1/events' ? EVENTS.filter((e) => e.seq >= 5) : { id: 'r1', title: 'Build todo', status: 'executing', strategy: null }
      )
    } as unknown as ApiClient
    render(<ObservabilityView api={current} runId="r1" />)
    fireEvent.click(await screen.findByLabelText('Developer details'))
    fireEvent.click(screen.getByRole('tab', { name: 'Callbacks' }))
    expect(await screen.findByRole('option', { name: 'LangGraph' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: /CrewAI/ })).toBeNull()
    expect(screen.queryByRole('option', { name: /ADK/ })).toBeNull()
  })
})

describe('ObservabilityView overview', () => {
  it('opens on the overview, hides developer tabs until asked, and hides an empty Blackboard', async () => {
    const empty = {
      get: vi.fn(async (path: string) =>
        path.endsWith('/tasks') ? [] : path.endsWith('/events') ? [] : { id: 'r2', title: 'Mission run', status: 'completed', strategy: null }
      )
    } as unknown as ApiClient
    render(<ObservabilityView api={empty} runId="r2" />)

    expect(await screen.findByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.queryByRole('tab', { name: 'Blackboard' })).toBeNull()
    expect(screen.queryByRole('tab', { name: 'Callbacks' })).toBeNull()
    fireEvent.click(screen.getByLabelText('Developer details'))
    expect(screen.getByRole('tab', { name: 'Callbacks' })).toBeInTheDocument()
  })
})
