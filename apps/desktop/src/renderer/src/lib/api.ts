import type { BackendConfig } from '../../../preload/api'

// ---------- Backend response types (mirror apps/backend/app/api/schemas.py) ----------

export interface ProviderHealth {
  provider: string
  available: boolean
  model: string
  configured?: boolean
  detail: string | null
}

export interface ProviderStatus {
  health: ProviderHealth
  order_position: number | null
  cooldown_s: number
  cooldown_reason: string | null
  rate_limit: Record<string, string>
}

export interface ProvidersInfo {
  order: string[]
  order_by_complexity: Record<string, string[]>
  providers: Record<string, ProviderStatus>
}

export interface LlmTestResult {
  provider: string
  model: string
  content: string | null
  latency_ms: number
  input_tokens: number | null
  output_tokens: number | null
  error: string | null
}

export interface HealthInfo {
  status: 'ok'
  version: string
  /** When the backend process started (ISO, UTC). Older backends do not send these two. */
  started_at?: string
  uptime_s?: number
  db: 'ok' | 'unavailable'
  providers: Record<string, ProviderHealth>
}

/** GET /api/system/readiness (apps/backend/app/api/system.py). */
export interface PullState {
  state: 'idle' | 'pulling' | 'done' | 'failed'
  image: string | null
  message: string | null
}

export interface SystemReadiness {
  docker: boolean
  /** Docker Desktop is on this computer (true whenever it is running, too). */
  docker_installed: boolean
  docker_error: string | null
  git: boolean
  /** Sandbox image name -> downloaded on this computer. */
  images: Record<string, boolean>
  pull: PullState
}

export interface Project {
  id: string
  name: string
  workspace_path: string
  git_enabled: boolean
  created_at: string
  updated_at: string
}

export interface TreeEntry {
  name: string
  path: string
  type: 'file' | 'directory'
  size: number | null
}

export interface FileContent {
  path: string
  content: string | null
  hash: string
  size: number
  binary: boolean
  too_large: boolean
}

export interface FileWritten {
  path: string
  hash: string
}

// ---------- Client ----------

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly body: unknown
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

type Query = Record<string, string | undefined>

export interface ApiClient {
  get<T>(path: string, query?: Query): Promise<T>
  /** A text answer (a Markdown report) instead of JSON. */
  getText(path: string): Promise<string>
  post<T>(path: string, body?: unknown): Promise<T>
  put<T>(path: string, body: unknown): Promise<T>
  patch<T>(path: string, body: unknown): Promise<T>
  delete<T = void>(path: string): Promise<T>
}

export function createApiClient(config: BackendConfig, fetchFn: typeof fetch = fetch): ApiClient {
  async function fetchResponse(
    method: string,
    path: string,
    body?: unknown,
    query?: Query
  ): Promise<{ response: Response; text: string }> {
    const url = new URL(`/api${path}`, config.url)
    for (const [key, value] of Object.entries(query ?? {})) {
      if (value !== undefined) url.searchParams.set(key, value)
    }
    const headers: Record<string, string> = {}
    if (config.token) headers['Authorization'] = `Bearer ${config.token}`
    if (body !== undefined) headers['Content-Type'] = 'application/json'

    const response = await fetchFn(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body)
    })
    return { response, text: await response.text() }
  }

  function failure(response: Response, data: unknown): ApiError {
    const detail = (data as { detail?: unknown } | null)?.detail
    return new ApiError(response.status, typeof detail === 'string' ? detail : `HTTP ${response.status}`, data)
  }

  async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
    const { response, text } = await fetchResponse(method, path, body, query)
    const data: unknown = text ? JSON.parse(text) : null
    if (!response.ok) throw failure(response, data)
    return data as T
  }

  async function requestText(path: string): Promise<string> {
    const { response, text } = await fetchResponse('GET', path)
    if (!response.ok) {
      let data: unknown = null
      try {
        data = text ? JSON.parse(text) : null
      } catch {
        data = null
      }
      throw failure(response, data)
    }
    return text
  }

  return {
    get: (path, query) => request('GET', path, undefined, query),
    getText: (path) => requestText(path),
    post: (path, body) => request('POST', path, body),
    put: (path, body) => request('PUT', path, body),
    patch: (path, body) => request('PATCH', path, body),
    delete: (path) => request('DELETE', path)
  }
}

// ---------- Conversations and runs ----------

export type ChatMode = 'ask' | 'edit' | 'auto'

export interface Conversation {
  id: string
  project_id: string
  title: string
  summary: string | null
  created_at: string
  updated_at: string
}

export interface RouteInfo {
  route: 'answer' | 'clarify' | 'run'
  request_type: string
  complexity: 'low' | 'medium' | 'high'
  confidence: number | null
  strategy: string | null
  fallback_used: boolean
  policy_note: string | null
  reason: string
  decision_id: string
}

export interface ContextSources {
  files: { path: string; reason: 'mentioned' | 'prior_run' | 'search'; truncated: boolean }[]
  omitted_files: string[]
  messages: number
  summary: boolean
  prior_runs: number
}

export interface LlmInfo {
  provider: string
  model: string
  latency_ms: number
  input_tokens: number | null
  output_tokens: number | null
}

export interface AssistantMetadata {
  kind: 'answer' | 'clarification' | 'run_started' | 'error'
  route: RouteInfo
  context: ContextSources
  llm: LlmInfo | null
  run_id: string | null
}

export interface ChatMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  mode: ChatMode | null
  content: string
  metadata: Partial<AssistantMetadata>
  created_at: string
}

export interface MessageExchange {
  user_message: ChatMessage
  assistant_message: ChatMessage
  run_id: string | null
}

export interface Run {
  id: string
  project_id: string
  conversation_id: string | null
  parent_run_id: string | null
  triggering_message_id: string | null
  title: string
  status: string
  complexity: string | null
  strategy: string | null
  last_event_seq: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

/** Run statuses after which no further events arrive until the user acts. */
export const SETTLED_RUN_STATUSES = new Set([
  'awaiting_approval',
  'completed',
  'failed',
  'cancelled',
  'applied',
  'rejected',
  'reverted'
])

export interface Task {
  id: string
  run_id: string
  title: string
  description: string
  acceptance_criteria: string[]
  target_files: string[]
  status: string
  complexity: string | null
  priority: number
  claimed_by: string | null
  claimed_at: string | null
  lease_expires_at: string | null
  attempts: number
  max_attempts: number
  created_at: string
  updated_at: string
  /** Ids of the Blackboard tasks this one waits for. */
  depends_on: string[]
}

export interface FileDiff {
  path: string
  change_type: 'added' | 'modified' | 'deleted'
  status: string
  original: string | null
  modified: string | null
  diff: string
}

export interface RunDiff {
  run_id: string
  base_commit: string | null
  files: FileDiff[]
}
