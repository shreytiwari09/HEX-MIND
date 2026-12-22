import { describe, expect, it } from 'vitest'

import type { AgentEvent } from '../../generated/events'
import { ago, personaOf, teamActivity } from './team'

let seq = 0
function ev(type: string, agent_id: string | null, payload: Record<string, unknown>, ts = '2026-11-22T01:00:00Z'): AgentEvent {
  seq += 1
  return { type, agent_id, payload, seq, ts, run_id: 'r', event_id: String(seq), schema_version: 10, task_id: null } as unknown as AgentEvent
}

const feature = (status: string, persona: string, ts?: string) =>
  ev('feature_status_changed', 'mission_runner', { status, persona, title: 'Calculator engine', feature_id: 'f', attempts: 1, commit: null }, ts)

describe('team activity from real events', () => {
  it('maps agent ids to personas and leaves shared infrastructure unassigned', () => {
    expect(personaOf('backend_01')).toBe('backend')
    expect(personaOf('qa_acceptance_01')).toBe('qa')
    expect(personaOf('review_calc_ui')).toBe('code-reviewer')
    expect(personaOf('review-calc-ui')).toBe('code-reviewer')
    expect(personaOf('pm_scoping')).toBe('pm')
    expect(personaOf('security_review_01')).toBe('security')
    expect(personaOf('sandbox')).toBeNull()
    expect(personaOf(null)).toBeNull()
  })

  it('shows who is working now and what they are doing, from the latest event', () => {
    const team = teamActivity(
      [
        feature('in_progress', 'backend', '2026-11-22T01:00:00Z'),
        ev('tool_called', 'backend_01', { tool: 'write_file', ok: true, summary: 'src/calculator.py: created' }),
        ev('check_started', 'sandbox', { name: 'test' })
      ],
      true
    )
    expect(team[0]).toMatchObject({ id: 'backend', name: 'Backend', state: 'working', since: '2026-11-22T01:00:00Z' })
    expect(team[0].doing).toBe('Running "test" in the sandbox') // the sandbox check belongs to whoever is working
    expect(team[0].steps.map((s) => s.text)).toContain('Writing src/calculator.py')
  })

  it('a finished member shows its last result, not "Thinking", and nobody works on a stopped mission', () => {
    const events = [
      feature('in_progress', 'backend'),
      ev('llm_call_started', 'backend_01', { model: 'm', provider: 'p', purpose: 'coder' }),
      ev('llm_call_completed', 'backend_01', { ok: true, model: 'm', provider: 'p', purpose: 'coder', input_tokens: 10, output_tokens: 5, latency_ms: 1, attempts: 1, error: null, replayed: false, request_sha256: null, response_sha256: null }),
      feature('done', 'backend'),
      ev('llm_call_started', 'pm_scoping', { model: 'm', provider: 'p', purpose: 'planner' })
    ]
    const team = teamActivity(events, false)
    const backend = team.find((m) => m.id === 'backend')!
    expect(backend).toMatchObject({ state: 'done', doing: 'Finished "Calculator engine"', calls: 1, tokensIn: 10, tokensOut: 5 })
    expect(team.find((m) => m.id === 'pm')!.doing).not.toMatch(/^Thinking/)
    expect(team.every((m) => m.state !== 'working')).toBe(true)
  })

  it('validators work from their start to their verdict', () => {
    const team = teamActivity(
      [
        ev('validator_started', 'qa', { validator: 'qa', milestone_id: 'm1', round: 1 }),
        ev('validator_reported', 'qa', { validator: 'qa', milestone_id: 'm1', round: 1, verdict: 'fail', findings: 2, blocking: 1 })
      ],
      true
    )
    expect(team[0]).toMatchObject({ id: 'qa', state: 'failed', doing: 'Verdict on m1: fail, 2 findings' })
  })

  it('names the automatic secret scan when it reports', () => {
    const report = { validator: 'secret-scan', milestone_id: 'm1', round: 1, verdict: 'fail', findings: 1, blocking: 1 }
    const team = teamActivity([ev('validator_reported', 'secret-scan', report)], true)
    expect(team).toHaveLength(1)
    expect(team[0]).toMatchObject({ name: 'Secret scan', state: 'failed' })
  })

  it('credits in-process worker agents under mission_runner to their persona', () => {
    const agent = (name: string, parent = 'mission_runner') =>
      ev('agent_started', name, { agent: name, framework: 'langgraph', kind: 'agent', parent })
    const team = teamActivity(
      [
        ev('agent_started', 'mission_runner', { agent: 'mission_runner', framework: 'langgraph', kind: 'graph', parent: null }),
        feature('in_progress', 'backend'),
        agent('backend_01'),
        ev('callback_fired', 'backend_01', { framework: 'langgraph', hook: 'model_start', agent: 'backend_01', detail: 'm' }),
        ev('tool_called', 'backend_01', { tool: 'write_file', ok: true, summary: 'app.py: created' }),
        ev('validator_started', 'qa_acceptance_01', { validator: 'qa', milestone_id: 'm1', round: 1 }),
        agent('qa_acceptance_01')
      ],
      true
    )
    expect(team.map((m) => m.id).sort()).toEqual(['backend', 'qa']) // mission_runner is shared, not a member
    expect(team.find((m) => m.id === 'backend')!.steps.map((s) => s.text)).toContain('Writing app.py')
    expect(team.find((m) => m.id === 'qa')!.state).toBe('working')
  })

  it('treats every node of the mission graph as shared, and credits workers under the attempt node', () => {
    const node = (name: string, parent: string | null) =>
      ev('agent_started', name, { agent: name, framework: 'langgraph', kind: 'step', parent })
    for (const name of ['mission', 'prepare', 'next_milestone', 'acceptance_tests', 'features', 'build_feature', 'validate', 'finish', 'gate', 'attempt', 'decide']) {
      expect(personaOf(name)).toBeNull()
    }
    const team = teamActivity(
      [
        node('mission', null),
        node('prepare', 'mission'),
        node('next_milestone', 'mission'),
        node('features', 'mission'),
        node('build_feature', 'mission'),
        feature('in_progress', 'backend'),
        node('gate', 'build_feature'),
        node('attempt', 'build_feature'),
        ev('agent_started', 'backend_01', { agent: 'backend_01', framework: 'langgraph', kind: 'agent', parent: 'attempt' }),
        ev('tool_called', 'backend_01', { tool: 'write_file', ok: true, summary: 'app.py: created' }),
        node('decide', 'build_feature'),
        feature('done', 'backend')
      ],
      true
    )
    expect(team.map((m) => m.id)).toEqual(['backend']) // no member for the graph or its nodes
    expect(team[0]).toMatchObject({ state: 'done' })
    expect(team[0].steps.map((s) => s.text)).toContain('Writing app.py')
  })

  it('still reads runs recorded with the persona_crew wrapper', () => {
    expect(personaOf('persona_crew')).toBeNull()
    const team = teamActivity(
      [
        feature('in_progress', 'backend'),
        ev('agent_started', 'persona_crew', { agent: 'persona_crew', framework: 'langgraph', kind: 'remote_a2a', parent: 'mission_runner' }),
        ev('agent_started', 'backend_01', { agent: 'backend_01', framework: 'crewai', kind: 'crew', parent: 'persona_crew' })
      ],
      true
    )
    expect(team.map((m) => m.id)).toEqual(['backend'])
  })

  it('words tool calls as plain sentences', () => {
    const say = (tool: string, summary: string, ok = true) =>
      teamActivity([feature('in_progress', 'backend'), ev('tool_called', 'backend_01', { tool, ok, summary })], true)[0].steps.at(-1)?.text
    expect(say('run_check', 'test: exit 0')).toBe('Running the "test" check')
    expect(say('git_diff', 'diff')).toBe('Using git diff')
    expect(say('write_file', 'app.py: created', false)).toBe('Writing app.py (it failed)')
    expect(say('list_features', 'scaffold | m1')).toBe('Reading the plan')
  })

  it('formats elapsed time', () => {
    const now = Date.parse('2026-11-22T01:02:05Z')
    expect(ago('2026-11-22T01:02:00Z', now)).toBe('5 s')
    expect(ago('2026-11-22T01:00:00Z', now)).toBe('2 min 5 s')
    expect(ago(null, now)).toBe('')
  })
})
