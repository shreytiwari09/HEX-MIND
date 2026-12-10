import { Bot } from 'lucide-react'
import { EmptyState } from '../../components/EmptyState'
import type { AgentEvent } from '../../generated/events'
import { deriveTopology, type TopologyNode } from './derive'
import { FrameworkBadge } from './FrameworkBadge'

const PATTERN: Record<string, string> = {
  graph: 'LangGraph graph',
  step: 'Deterministic node',
  tool_loop: 'Agent ⇄ tools',
  tools: 'Tool node',
  sequential: 'Sequential',
  loop: 'Loop · reflection',
  loop_graph: 'Loop graph · reflection',
  parallel: 'Parallel',
  llm: 'LLM agent',
  custom: 'Deterministic step',
  agent: 'LangGraph agent',
  // Only runs recorded before the agents moved in-process (D89) carry these two.
  crew: 'CrewAI crew (older runs)',
  remote_a2a: 'A2A remote agent (older runs)'
}

/**
 * Criteria 4 and 7: the agent pattern as it actually ran (built from the parent recorded on
 * each agent_started event), with running agents highlighted and each node's framework.
 */
export function PatternTopology({ events }: { events: AgentEvent[] }) {
  const roots = deriveTopology(events)
  if (roots.length === 0) return <EmptyState title="No agents have started" icon={Bot} />

  return (
    <div className="obs-topology">
      <p className="obs-note">
        LangGraph graphs orchestrate the run and the agents (<FrameworkBadge framework="langgraph" />) do the planning
        and coding in the same process. Highlighted nodes are running now.
      </p>
      <ul className="topology" role="tree" aria-label="Agent topology">
        {roots.map((node) => (
          <TopologyItem key={node.name} node={node} />
        ))}
      </ul>
    </div>
  )
}

function TopologyItem({ node }: { node: TopologyNode }) {
  return (
    <li role="treeitem" aria-expanded={node.children.length > 0 ? true : undefined}>
      <div className="topology__node" data-active={node.active} data-failed={node.failed} data-kind={node.kind}>
        <span className="topology__name mono">{node.name}</span>
        <FrameworkBadge framework={node.framework} />
        <span className="topology__pattern">{PATTERN[node.kind] ?? node.kind}</span>
        {node.failed && <span className="topology__failed">failed</span>}
        {node.invocations > 1 && (
          <span className="topology__count" title="Times this agent ran">
            ×{node.invocations}
          </span>
        )}
      </div>
      {node.children.length > 0 && (
        <ul role="group">
          {node.children.map((child) => (
            <TopologyItem key={child.name} node={child} />
          ))}
        </ul>
      )}
    </li>
  )
}
