import type { Framework } from './derive'

const LABELS: Record<Framework, string> = { adk: 'ADK', langgraph: 'LangGraph', crewai: 'CrewAI' }
const TITLES: Record<Framework, string> = {
  adk: 'Google ADK agent (recorded before the move to LangGraph)',
  langgraph: 'LangGraph graph or node',
  crewai: 'CrewAI crew (recorded before CrewAI was removed)'
}

/** Criterion 7: which framework runs this agent, colour-coded everywhere it appears. */
export function FrameworkBadge({ framework }: { framework: Framework }) {
  return (
    <span className="framework-badge" data-framework={framework} title={TITLES[framework]}>
      {LABELS[framework]}
    </span>
  )
}
