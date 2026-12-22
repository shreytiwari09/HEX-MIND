// Mirror of apps/backend/app/api/missions.py. Keep in sync by hand; the event types are generated.

export type MissionStatus =
  | 'draft'
  | 'scoping'
  | 'awaiting_approval'
  | 'running'
  | 'paused'
  | 'needs_user'
  | 'completed'
  | 'applied'
  | 'kept'
  | 'discarded'
  | 'cancelled'
  | 'failed'

export type FeatureStatus = 'pending' | 'in_progress' | 'done' | 'failed' | 'skipped'
// completed: every feature is done. passed: every required validator passed it. failed: validators
// still found problems after the team's fixes. accepted: you chose to go on despite that.
export type MilestoneStatus = 'pending' | 'active' | 'completed' | 'passed' | 'failed' | 'accepted'

export interface MissionFeature {
  id: string
  title: string
  persona: string
  status: FeatureStatus
  attempts: number
  commit: string | null
  description: string
  preconditions: string[]
  expected_behavior: string[]
  contract_refs: string[]
  extra_skills: string[]
  target_files: string[]
}

export interface MissionMilestone {
  id: string
  title: string
  status: MilestoneStatus
  validators: string[]
  features: MissionFeature[]
}

export interface MissionApply {
  state: 'applied' | 'reverted'
  files: string[]
  commit: string | null
  commit_error: string | null
  include_mission_files: boolean
}

export interface Criterion {
  id: string
  text: string
  how: 'unit test' | 'api test' | 'browser' | 'typecheck' | 'security review'
  feature: string | null
}

export interface Mission {
  id: string
  project_id: string
  run_id: string
  title: string
  idea: string
  status: MissionStatus
  branch: string
  budget_usd: number | null
  spent_usd: number
  tokens_in: number
  tokens_out: number
  created_at: string
  started_at: string | null
  finished_at: string | null
  milestones: MissionMilestone[]
  validation_contract: Criterion[]
  apply: MissionApply | null
  /** The prompt variant it ran under, if any. */
  variant_id?: string | null
  /** How the team shares state: the mission board, or only the messages it is sent. */
  coordination?: 'blackboard' | 'messaging'
}

export interface Need {
  id: string
  mission_id: string
  feature_id: string | null
  kind:
    | 'feature_failed'
    | 'provider_unavailable'
    | 'budget_reached'
    | 'persona_budget_reached'
    | 'milestone_failed'
    | 'validator_unavailable'
    | 'security_unproven'
  summary: string
  evidence: Record<string, unknown>
  options: string[]
  status: 'open' | 'answered'
  created_at: string
}

export interface Checkpoint {
  commit: string
  label: string
  feature_id: string | null
  created_at: string
}

export interface MissionDiffFile {
  path: string
  change_type: 'added' | 'modified' | 'deleted'
  status: string
  original: string | null
  modified: string | null
  diff: string
}

export interface MissionDiff {
  run_id: string
  base_commit: string | null
  files: MissionDiffFile[]
}

export interface CostRow {
  spent_usd: number
  calls: number
  tokens_in: number
  tokens_out: number
}

export interface PersonaCost extends CostRow {
  persona_id: string | null
  budget_usd: number | null
}

export interface ModelCost extends CostRow {
  provider: string
  model: string
}

export interface Costs {
  total_usd: number
  budget_usd: number | null
  tokens_in: number
  tokens_out: number
  calls: number
  /** Successful calls whose model has no known price: their cost is not in the totals. */
  unpriced_calls: number
  by_persona: PersonaCost[]
  by_model: ModelCost[]
}

export interface DelegationAssignment {
  persona_id: string
  connection: string | null
  model: string
  set_by: 'user' | 'auto'
  reason: string | null
  escalate_model: string | null
  budget_usd: number | null
}

export interface Delegation {
  assignments: DelegationAssignment[]
  /** Fallbacks, key rotations, escalations, budget warnings and Needs-you items, oldest first. */
  events: import('../../generated/events').AgentEvent[]
}

export interface ValidatorFinding {
  feature_id: string | null
  file: string | null
  line: number | null
  severity: 'info' | 'minor' | 'major' | 'critical'
  message: string
  evidence: string | null
  /** The security reviewer called it critical but could not prove it: the user decides. */
  needs_decision?: boolean
}

export interface ValidatorReportView {
  milestone_id: string
  validator: string
  round: number
  verdict: 'pass' | 'fail' | 'needs_user'
  findings: ValidatorFinding[]
  commands: { command: string; exit_code: number; duration_s: number; summary: string }[]
  created_at: string
}

// ---------- PM scoping chat and plan review (PRD F2; mirrors api/scoping.py) ----------

export interface ScopingMessage {
  role: 'user' | 'pm'
  content: string
  questions?: string[]
  at: string
}

export interface PlanFeature {
  id: string
  title: string
  persona: string
  description?: string
  expected_behavior: string[]
}

export interface PlanMilestone {
  id: string
  title: string
  validators: string[]
  features: PlanFeature[]
}

export interface MissionPlanDoc {
  title: string
  milestones: PlanMilestone[]
  validation_contract?: Criterion[]
}

export interface ScopingSession {
  id: string
  project_id: string
  run_id: string
  idea: string
  /** asking: the PM wants answers. planned: a plan is ready. started/abandoned: closed. */
  status: 'asking' | 'planned' | 'started' | 'abandoned'
  messages: ScopingMessage[]
  plan: MissionPlanDoc | null
  /** Whether the security reviewer is in the plan and why; null when the plan does not say. */
  security_note?: string | null
  prd: string | null
  /** Why the last PM turn gave no usable answer, if it did not. */
  error: string | null
  budget_usd: number | null
  mission_id: string | null
  /** Advanced research: researchers looked things up on the web before the PM planned. */
  research?: boolean
  research_notes?: ResearchNotes | null
  /** What the calls cost so far, from the provider layer: only calls with a known price. */
  cost_usd: number
  /** Calls that answered with no known price, so `cost_usd` does not include them. */
  unpriced_calls?: number
  created_at: string
  updated_at: string
}

/** What one researcher found for one question. `sources` are only addresses its tools really
 * showed it; `credits` is Tavily's own figure, null when unknown. */
export interface ResearchFinding {
  question: string
  answer: string
  sources: { title: string; url: string; read?: boolean }[]
  /** Each fact with its source and the quote the backend looked for in what the researcher read. */
  claims?: ResearchClaim[]
  gaps: string
  searches: number
  pages: number
  credits: number | null
  error: string | null
}

export interface ResearchClaim {
  claim: string
  url: string
  title: string
  quote: string
  /** verified: the quote is on the page it read. snippet: only in a search snippet. */
  status: 'verified' | 'snippet' | 'unverified'
}

export interface ResearchNotes {
  at: string
  questions: string[]
  findings: ResearchFinding[]
  credits: number | null
}

// ---------- The mission report (PRD D94; mirrors apps/backend/app/reports/mission_report.py) ----------
// A null number was not recorded and is shown as "unknown". Money is an exact decimal string.

export interface ReportSummary {
  mission_id: string
  title: string
  idea: string
  status: string
  models_used: string[]
  created_at: string
  started_at: string | null
  started_at_source: 'recorded' | 'first_running_event' | 'first_event' | 'none'
  finished_at: string | null
  wall_s: number | null
  waiting_s: number | null
  waiting_open: number
  paused_s: number | null
  active_s: number | null
  backend_started_at: string
  backend_uptime_s: number
  backend_restarts: number | null
  notes: string[]
}

export interface ReportTotals {
  calls: number
  errors: number
  tokens_in: number | null
  tokens_cached: number | null
  tokens_out: number | null
  cost_usd: string
  /** Successful calls with no known price: their cost is not in `cost_usd`. */
  unpriced_calls: number
  replayed: number
}

export interface ReportAgent {
  agent: string
  persona: string | null
  source: 'agent' | 'calls' | 'grouped'
  runs: number
  finished_runs: number
  time_s: number | null
  calls: number
  tokens_in: number | null
  tokens_cached: number | null
  tokens_out: number | null
  cost_usd: string
  priced_calls: number
  unpriced_calls: number
  files_changed: string[]
  tools: Record<string, number>
  skills_loaded: string[]
}

export interface ReportCheck {
  name: string
  exit_code: number | null
  duration_ms: number | null
}

export interface ReportRejection {
  attempt: number
  detail: string
  feedback: string | null
  counted: boolean
}

export interface ReportFeature {
  key: string
  title: string
  milestone: string
  persona: string
  outcome: string
  attempts: number
  elapsed_s: number | null
  checks: ReportCheck[]
  rejected: ReportRejection[]
}

export interface ReportValidator {
  validator: string
  round: number
  verdict: string
  findings: number
  blocking: number
}

export interface ReportMilestone {
  key: string
  title: string
  status: string
  validators: string[]
  rounds: number
  reports: ReportValidator[]
  answers: string[]
}

export interface ReportModel {
  provider: string
  model: string
  calls: number
  errors: number
  tokens_in: number | null
  tokens_cached: number | null
  tokens_out: number | null
  cost_usd: string
  priced_calls: number
  unpriced_calls: number
  median_latency_ms: number | null
  fallbacks: number
  replayed: number
}

export interface ReportProcess {
  escalations: number
  provider_fallbacks: number
  key_rotations: number
  guardrail_triggers: number
  budget_warnings: string[]
  rejected_attempts: number
  provider_outages: number
  needs_raised: Record<string, number>
}

export interface MissionReport {
  generated_at: string
  summary: ReportSummary
  totals: ReportTotals
  agents: ReportAgent[]
  features: ReportFeature[]
  milestones: ReportMilestone[]
  models: ReportModel[]
  process: ReportProcess
  changes: {
    source: string
    files: { path: string; change_type: string | null }[]
    mission_files_hidden: number
    checkpoints: { commit: string; label: string; created_at: string }[]
    apply_state: string | null
    apply_commit: string | null
    apply_files: number | null
  }
}
