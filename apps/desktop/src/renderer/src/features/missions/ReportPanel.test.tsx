import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ApiClient } from '../../lib/api'
import { ReportPanel } from './ReportPanel'
import type { MissionReport } from './types'

const REPORT: MissionReport = {
  generated_at: '2026-12-09T12:00:00Z',
  summary: {
    mission_id: '11111111-2222-3333-4444-555555555555',
    title: 'Todo app',
    idea: 'A todo app',
    status: 'completed',
    models_used: ['groq/m1'],
    created_at: '2026-12-09T10:00:00Z',
    started_at: '2026-12-09T10:05:00Z',
    started_at_source: 'recorded',
    finished_at: '2026-12-09T11:07:03Z',
    wall_s: 3723,
    waiting_s: 600,
    waiting_open: 0,
    paused_s: 120,
    active_s: 3003,
    backend_started_at: '2026-12-09T09:00:00Z',
    backend_uptime_s: 7200,
    backend_restarts: null,
    notes: ['The start time was not recorded; the first time the mission ran is used.']
  },
  totals: {
    calls: 6,
    errors: 1,
    tokens_in: 1517,
    tokens_cached: null,
    tokens_out: 308,
    cost_usd: '0.5012346',
    unpriced_calls: 2,
    replayed: 0
  },
  agents: [
    { agent: 'backend_01', persona: 'backend', source: 'agent', runs: 2, finished_runs: 2, time_s: 30, calls: 4, tokens_in: 1510, tokens_cached: 400, tokens_out: 300, cost_usd: '0.0012346', priced_calls: 2, unpriced_calls: 1, files_changed: ['src/a.js', 'src/b.js'], tools: { read_file: 2 }, skills_loaded: ['coding-standards'] },
    { agent: 'frontend_01', persona: 'frontend', source: 'agent', runs: 1, finished_runs: 1, time_s: 90, calls: 1, tokens_in: null, tokens_cached: null, tokens_out: null, cost_usd: '0', priced_calls: 0, unpriced_calls: 1, files_changed: [], tools: {}, skills_loaded: [] },
    { agent: 'qa_01', persona: null, source: 'agent', runs: 1, finished_runs: 0, time_s: null, calls: 0, tokens_in: null, tokens_cached: null, tokens_out: null, cost_usd: '0', priced_calls: 0, unpriced_calls: 0, files_changed: [], tools: {}, skills_loaded: [] }
  ],
  features: [
    {
      key: 'todo-api',
      title: 'Todo API',
      milestone: 'm2',
      persona: 'backend',
      outcome: 'done',
      attempts: 2,
      elapsed_s: 170,
      checks: [{ name: 'test', exit_code: 1, duration_ms: 4200 }, { name: 'test', exit_code: null, duration_ms: null }],
      rejected: [{ attempt: 1, detail: 'the quick check failed', feedback: '1 test failed', counted: true }]
    }
  ],
  milestones: [
    {
      key: 'm2',
      title: 'Backend',
      status: 'passed',
      validators: ['code-reviewer'],
      rounds: 2,
      reports: [{ validator: 'code-reviewer', round: 1, verdict: 'fail', findings: 2, blocking: 1 }],
      answers: ['milestone_failed: accept']
    }
  ],
  models: [
    { provider: 'groq', model: 'm1', calls: 4, errors: 1, tokens_in: 1510, tokens_cached: 400, tokens_out: 300, cost_usd: '0.5012346', priced_calls: 3, unpriced_calls: 0, median_latency_ms: 100, fallbacks: 1, replayed: 0 },
    { provider: 'free', model: 'x', calls: 2, errors: 0, tokens_in: null, tokens_cached: null, tokens_out: null, cost_usd: '0', priced_calls: 0, unpriced_calls: 2, median_latency_ms: null, fallbacks: 0, replayed: 0 }
  ],
  process: { escalations: 1, provider_fallbacks: 2, key_rotations: 0, guardrail_triggers: 1, budget_warnings: ['mission at 80%'], rejected_attempts: 1, provider_outages: 1, needs_raised: { feature_failed: 1 } },
  changes: { source: 'git diff of the mission branch against where it started', files: [{ path: 'src/a.js', change_type: 'added' }], mission_files_hidden: 2, checkpoints: [], apply_state: null, apply_commit: null, apply_files: null }
}

function makeApi(report: unknown = REPORT, markdown: unknown = '# Mission report: Todo app\n') {
  return {
    get: vi.fn(async () => {
      if (report instanceof Error) throw report
      return report
    }),
    getText: vi.fn(async () => {
      if (markdown instanceof Error) throw markdown
      return markdown as string
    }),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn()
  } as unknown as ApiClient & { get: ReturnType<typeof vi.fn>; getText: ReturnType<typeof vi.fn> }
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:report')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => vi.restoreAllMocks())

describe('ReportPanel', () => {
  it('shows the time cards, the totals and the notes from the recorded data', async () => {
    const api = makeApi()
    render(<ReportPanel api={api} missionId="m1" refreshKey="a" />)

    const summary = await screen.findByLabelText('Summary')
    expect(within(summary).getByText('1h 02m 03s')).toBeInTheDocument() // wall time
    expect(within(summary).getByText('50m 03s')).toBeInTheDocument() // active time
    expect(within(summary).getByText('10m 00s')).toBeInTheDocument() // waiting for you
    expect(within(summary).getByText('2m 00s')).toBeInTheDocument() // paused
    expect(within(summary).getByText('1,517 / unknown / 308')).toBeInTheDocument() // cached tokens were not reported
    expect(within(summary).getByText('$0.5012346')).toBeInTheDocument() // the exact decimal, as sent
    expect(screen.getByText(/2 calls had no known price, so the cost leaves them out/)).toBeInTheDocument()
    expect(screen.getByText(/restarts that interrupted this mission: unknown/)).toBeInTheDocument()
    expect(screen.getByText(/The start time was not recorded/)).toBeInTheDocument()
    expect(api.get).toHaveBeenCalledWith('/missions/m1/report')
  })

  it('draws working time per agent only for agents with a finished run, and says which are unknown', async () => {
    render(<ReportPanel api={makeApi()} missionId="m1" refreshKey="a" />)

    const bars = await screen.findByRole('region', { name: 'Working time per agent' })
    expect(within(bars).getByText('backend_01')).toBeInTheDocument()
    expect(within(bars).getByText('1m 30s')).toBeInTheDocument()
    expect(within(bars).queryByText('qa_01')).toBeNull()
    expect(screen.getByText(/Working time is unknown for qa_01/)).toBeInTheDocument()
  })

  it('fills the agent, feature, milestone, model and process tables, with "unknown" where nothing was recorded', async () => {
    render(<ReportPanel api={makeApi()} missionId="m1" refreshKey="a" />)

    const agents = await screen.findByRole('table', { name: 'Agents' })
    const backend = within(agents).getByText('backend_01').closest('tr')!
    expect(within(backend).getByText('$0.0012346 (+1 unpriced)')).toBeInTheDocument()
    expect(within(backend).getByText('coding-standards')).toBeInTheDocument()
    const qa = within(agents).getByText('qa_01').closest('tr')!
    expect(within(qa).getAllByText('unknown').length).toBeGreaterThanOrEqual(3) // persona, time, tokens
    const frontend = within(agents).getByText('frontend_01').closest('tr')!
    expect(within(frontend).getByText('unknown (1 unpriced)')).toBeInTheDocument() // never $0

    const features = screen.getByRole('table', { name: 'Features' })
    expect(within(features).getByText('2m 50s')).toBeInTheDocument()
    expect(within(features).getByText(/test exit 1 in 4s; test exit unknown in unknown/)).toBeInTheDocument()
    expect(within(features).getByText('#1: the quick check failed')).toBeInTheDocument()

    const milestones = screen.getByRole('table', { name: 'Milestones' })
    expect(within(milestones).getByText('code-reviewer round 1: fail, 2 finding(s), 1 blocking')).toBeInTheDocument()
    expect(within(milestones).getByText('milestone_failed: accept')).toBeInTheDocument()

    const models = screen.getByRole('table', { name: 'Models' })
    expect(within(models).getByText('100 ms')).toBeInTheDocument()
    expect(within(models).getByText('unknown (2 unpriced)')).toBeInTheDocument()

    const process = screen.getByRole('table', { name: 'Process' })
    expect(within(process).getByText('mission at 80%')).toBeInTheDocument()
    expect(within(process).getByText('feature_failed x1')).toBeInTheDocument()
  })

  it('says unknown, not $0, when no call had a known price', async () => {
    const unpriced = { ...REPORT, totals: { ...REPORT.totals, calls: 3, errors: 0, unpriced_calls: 3, cost_usd: '0', tokens_in: null, tokens_out: null } }
    render(<ReportPanel api={makeApi(unpriced)} missionId="m1" refreshKey="a" />)

    const summary = await screen.findByLabelText('Summary')
    expect(within(summary).getByText('Cost').nextSibling).toHaveTextContent('unknown')
    expect(within(summary).getByText('unknown / unknown / unknown')).toBeInTheDocument()
  })

  it('downloads the Markdown through the API client and saves it as a file', async () => {
    const api = makeApi()
    const clicked: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(`${this.download}|${this.href}`)
    })
    render(<ReportPanel api={api} missionId="11111111-2222-3333-4444-555555555555" refreshKey="a" />)

    fireEvent.click(await screen.findByRole('button', { name: /Download \.md/ }))

    await waitFor(() => expect(clicked).toEqual(['hex-report-11111111.md|blob:report']))
    expect(api.getText).toHaveBeenCalledWith('/missions/11111111-2222-3333-4444-555555555555/report.md')
    const blob = (URL.createObjectURL as ReturnType<typeof vi.fn>).mock.calls[0][0] as Blob
    expect(await blob.text()).toBe('# Mission report: Todo app\n')
  })

  it('reports a failed download and a failed load instead of showing nothing', async () => {
    const api = makeApi(REPORT, new Error('HTTP 500'))
    render(<ReportPanel api={api} missionId="m1" refreshKey="a" />)

    fireEvent.click(await screen.findByRole('button', { name: /Download \.md/ }))
    expect(await screen.findByText(/Could not download the report: HTTP 500/)).toBeInTheDocument()

    render(<ReportPanel api={makeApi(new Error('HTTP 404'))} missionId="m2" refreshKey="a" />)
    expect(await screen.findByText(/Could not load the report: HTTP 404/)).toBeInTheDocument()
  })

  it('fetches again when the key changes', async () => {
    const api = makeApi()
    const { rerender } = render(<ReportPanel api={api} missionId="m1" refreshKey="a" />)
    await screen.findByLabelText('Summary')
    rerender(<ReportPanel api={api} missionId="m1" refreshKey="b" />)
    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2))
  })
})
