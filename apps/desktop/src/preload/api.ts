/** Contract between the preload bridge and the renderer. Keep this surface small and allowlisted:
 * getBackend, appInfo, pickWorkspace, onBackendStatus, restartBackend. */

export interface BackendConfig {
  /** Empty until the backend's port is known. */
  url: string
  /** Null until the backend answers its health check; the renderer reports this instead of calling it. */
  token: string | null
}

export interface AppInfo {
  version: string
  platform: string
}

/** The backend the app starts for itself (PRD D92). */
export type BackendPhase = 'starting' | 'ready' | 'failed'

export interface BackendStatus {
  phase: BackendPhase
  /** Why it failed; null otherwise. */
  reason: string | null
  /** The last lines the backend printed, with the access token removed; only sent when failed. */
  logTail: string[]
}

export interface HexApi {
  /** The backend's url and token. Read it again after the status becomes `ready`: a restart
   * gives the backend a new port and token. */
  getBackend(): Promise<BackendConfig>
  appInfo(): Promise<AppInfo>
  /** Opens the native folder picker; resolves to the absolute path, or null if cancelled. */
  pickWorkspace(): Promise<string | null>
  /** Calls back with the current backend status now and on every change; returns an unsubscribe. */
  onBackendStatus(callback: (status: BackendStatus) => void): () => void
  /** Stops the backend and starts a new one. Progress arrives through onBackendStatus. */
  restartBackend(): Promise<void>
}

export const IPC = {
  getBackend: 'hex:get-backend',
  appInfo: 'hex:app-info',
  pickWorkspace: 'hex:pick-workspace',
  backendStatus: 'hex:backend-status',
  /** main -> renderer push; the one channel the preload listens on. */
  backendStatusChanged: 'hex:backend-status-changed',
  restartBackend: 'hex:restart-backend'
} as const
