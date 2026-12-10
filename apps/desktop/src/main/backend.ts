/** Starts, watches and stops the backend the app runs for itself (PRD D92).
 *
 * Every launch picks a free loopback port and a random access token. The token goes only into
 * the backend's environment and, through the `getBackend` call, to the renderer: it is never
 * logged or written to a file. Everything that touches the system (spawn, fetch, ports, kill,
 * clock) can be replaced, so the tests run against a fake child process. */
import { spawn as nodeSpawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { appendFileSync, mkdirSync, renameSync, statSync } from 'node:fs'
import { createServer } from 'node:net'
import { homedir } from 'node:os'
import { join } from 'node:path'

import type { BackendConfig, BackendStatus } from '../preload/api'

export const INSTALLED_APP_ORIGIN = 'app://hexmind'
export const LOG_FILE = 'backend.log'
const MAX_LOG_BYTES = 5 * 1024 * 1024
const LOG_TAIL_LINES = 200
const POLL_MS = 500
const REQUEST_TIMEOUT_MS = 3000

/** The part of a child process the manager uses. */
export interface ChildHandle {
  pid?: number
  stdout: { on(event: 'data', listener: (chunk: Buffer | string) => void): unknown } | null
  stderr: { on(event: 'data', listener: (chunk: Buffer | string) => void): unknown } | null
  on(event: 'exit', listener: (code: number | null, signal: string | null) => void): unknown
  on(event: 'error', listener: (error: Error) => void): unknown
  kill(signal?: NodeJS.Signals): boolean
}

export interface SpawnOptions {
  cwd: string
  env: NodeJS.ProcessEnv
  /** Own process group on macOS and Linux, so the whole tree can be signalled at once. */
  detached: boolean
}

export interface BackendCommand {
  command: string
  args: string[]
  cwd: string
}

export interface CommandContext {
  isPackaged: boolean
  platform: NodeJS.Platform
  /** `app.getAppPath()`: apps/desktop when running from source. */
  appPath: string
  /** `process.resourcesPath`: where the installer puts the bundled Python and backend. */
  resourcesPath: string
}

/** How to start the backend. The only place that knows the paths: change them here.
 * From source: `uv run` in apps/backend (the repository root is two levels above apps/desktop).
 * Installed: the Python that ships next to the app, running the backend files that ship with it. */
export function resolveBackendCommand(ctx: CommandContext): BackendCommand {
  if (!ctx.isPackaged) {
    const root = join(ctx.appPath, '..', '..')
    return {
      command: 'uv',
      args: ['--directory', join(root, 'apps', 'backend'), 'run', 'python', '-m', 'app'],
      cwd: root
    }
  }
  const python =
    ctx.platform === 'win32'
      ? join(ctx.resourcesPath, 'python', 'python.exe')
      : join(ctx.resourcesPath, 'python', 'bin', 'python3')
  return { command: python, args: ['-m', 'app'], cwd: join(ctx.resourcesPath, 'backend') }
}

export interface BackendManagerOptions extends CommandContext {
  /** `app.getPath('userData')`: the backend keeps its data in `<userData>/data`, logs in `<userData>/logs`. */
  userDataDir: string
  /** The dev server's URL when running `electron-vite dev`; its origin is allowed by the backend's CORS. */
  devServerUrl?: string
  /** The user's home folder (macOS: `~/.docker/bin` goes on the backend's PATH). Default: `os.homedir()`. */
  homeDir?: string
  /** The environment of the app. Attach mode needs HEXMIND_BACKEND_URL and HEXMIND_API_TOKEN. */
  env?: NodeJS.ProcessEnv
  spawn?: (command: string, args: string[], options: SpawnOptions) => ChildHandle
  fetch?: typeof fetch
  pickPort?: () => Promise<number>
  randomToken?: () => string
  /** Send a signal to a child's whole process group (macOS and Linux). */
  signalGroup?: (pid: number, signal: NodeJS.Signals) => void
  /** Kill a process and everything it started (Windows: `taskkill /T /F`). */
  taskkill?: (pid: number) => Promise<void>
  /** The same, blocking: used only when the app is already exiting. */
  taskkillSync?: (pid: number) => void
  /** How long a stopping backend gets to exit after SIGTERM before it is killed. */
  stopGraceMs?: number
  /** How long the backend gets to answer its first health check. */
  readyTimeoutMs?: number
}

/** Where the Docker CLI and Homebrew tools live on macOS. An app opened from Finder or the Dock
 * gets only `/usr/bin:/bin:/usr/sbin:/sbin`, so `docker` would not be found without these. */
export function macToolDirs(home: string): string[] {
  return [
    '/usr/local/bin',
    '/opt/homebrew/bin',
    '/Applications/Docker.app/Contents/Resources/bin',
    join(home, '.docker', 'bin')
  ]
}

/** Appends the folders that are missing, after the ones already there (the user's PATH wins). */
export function appendToPath(current: string | undefined, dirs: string[]): string {
  const parts = (current ?? '').split(':').filter(Boolean)
  for (const dir of dirs) if (!parts.includes(dir)) parts.push(dir)
  return parts.join(':')
}

export function pickFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      const port = typeof address === 'object' && address ? address.port : 0
      server.close(() => (port ? resolve(port) : reject(new Error('no free port'))))
    })
  })
}

function defaultSignalGroup(pid: number, signal: NodeJS.Signals): void {
  try {
    process.kill(-pid, signal)
  } catch {
    process.kill(pid, signal) // not a group leader (or already gone): signal the process itself
  }
}

function defaultTaskkill(pid: number): Promise<void> {
  return new Promise((resolve) => {
    const child = nodeSpawn('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' })
    child.once('error', () => resolve())
    child.once('exit', () => resolve())
  })
}

function defaultTaskkillSync(pid: number): void {
  spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' })
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms))

/** One start of the backend. */
interface Run {
  child: ChildHandle | null
  exited: Promise<void>
  finish: () => void
  hasExited: boolean
  stopping: boolean
  config: BackendConfig
  /** Output of each stream not yet ended by a newline. */
  partial: { stdout: string; stderr: string }
}

type Listener = (status: BackendStatus) => void

export class BackendManager {
  private readonly o: BackendManagerOptions
  private readonly doSpawn: NonNullable<BackendManagerOptions['spawn']>
  private readonly doFetch: typeof fetch
  private readonly logPath: string
  private readonly listeners = new Set<Listener>()
  private current: Run | null = null
  private generation = 0
  private tail: string[] = []
  /** The running backend's token, removed from everything that is logged. */
  private secret: string | null = null
  private state: BackendStatus = { phase: 'starting', reason: null, logTail: [] }
  private queue: Promise<unknown> = Promise.resolve()

  constructor(options: BackendManagerOptions) {
    this.o = options
    this.doSpawn =
      options.spawn ??
      ((command, args, spawnOptions) =>
        nodeSpawn(command, args, {
          ...spawnOptions,
          stdio: ['ignore', 'pipe', 'pipe'],
          windowsHide: true
        }) as unknown as ChildHandle)
    this.doFetch = options.fetch ?? fetch
    this.logPath = join(options.userDataDir, 'logs', LOG_FILE)
  }

  get status(): BackendStatus {
    return this.state
  }

  /** The url and token for the renderer; the token is null until the backend answered. */
  get config(): BackendConfig {
    const run = this.current
    if (!run) return { url: '', token: null }
    return { url: run.config.url, token: this.state.phase === 'ready' ? run.config.token : null }
  }

  get logFile(): string {
    return this.logPath
  }

  onStatus(listener: Listener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** Start the backend (or attach to one named in the environment). Resolves when it has
   * answered its health check or failed; the status says which. */
  start(): Promise<void> {
    return this.enqueue(() => this.begin())
  }

  /** Stop the backend and start a new one, with a new port and token. */
  restart(): Promise<void> {
    return this.enqueue(async () => {
      await this.halt()
      await this.begin()
    })
  }

  /** Stop the backend and everything it started. */
  stop(): Promise<void> {
    return this.enqueue(() => this.halt())
  }

  /** Last resort for when the app is already exiting: kill the backend's process tree now. */
  killNow(): void {
    const run = this.current
    const pid = run?.child?.pid
    if (!run || run.hasExited || pid === undefined) return
    run.stopping = true
    try {
      if (this.platform === 'win32') (this.o.taskkillSync ?? defaultTaskkillSync)(pid)
      else (this.o.signalGroup ?? defaultSignalGroup)(pid, 'SIGKILL')
    } catch {
      // already gone
    }
  }

  // ---------- internals ----------

  private get platform(): NodeJS.Platform {
    return this.o.platform
  }

  private enqueue(job: () => Promise<void>): Promise<void> {
    const next = this.queue.then(job, job)
    this.queue = next.catch(() => undefined)
    return next
  }

  private setStatus(phase: BackendStatus['phase'], reason: string | null = null): void {
    this.state = { phase, reason, logTail: phase === 'failed' ? [...this.tail] : [] }
    for (const listener of this.listeners) listener(this.state)
  }

  private async begin(): Promise<void> {
    const generation = ++this.generation
    this.tail = []
    this.secret = null
    this.setStatus('starting')
    const env = this.o.env ?? process.env
    const attachUrl = env['HEXMIND_BACKEND_URL']
    const attachToken = env['HEXMIND_API_TOKEN']
    if (attachUrl && attachToken) {
      // Developer escape hatch: a backend that is already running.
      this.secret = attachToken
      this.current = this.newRun(null, { url: attachUrl.replace(/\/+$/, ''), token: attachToken })
      this.log(`attached to ${this.current.config.url}`)
      await this.waitUntilReady(generation, this.current)
      return
    }

    let port: number
    try {
      port = await (this.o.pickPort ?? pickFreePort)()
    } catch (err) {
      this.setStatus('failed', `Could not find a free port: ${errorText(err)}`)
      return
    }
    const token = (this.o.randomToken ?? (() => randomBytes(32).toString('hex')))()
    this.secret = token
    const config: BackendConfig = { url: `http://127.0.0.1:${port}`, token }
    const command = resolveBackendCommand(this.o)
    this.prepareLog()
    this.log(`starting the backend on port ${port}: ${command.command} ${command.args.join(' ')}`)

    let child: ChildHandle
    try {
      child = this.doSpawn(command.command, command.args, {
        cwd: command.cwd,
        env: this.childEnv(port, token),
        detached: this.platform !== 'win32'
      })
    } catch (err) {
      this.current = this.newRun(null, config)
      this.setStatus('failed', `Could not start the backend: ${errorText(err)}`)
      return
    }
    const run = this.newRun(child, config)
    this.current = run
    this.watch(generation, run, child, command)
    await this.waitUntilReady(generation, run)
  }

  private newRun(child: ChildHandle | null, config: BackendConfig): Run {
    let finish: () => void = () => undefined
    const exited = new Promise<void>((resolve) => {
      finish = resolve
    })
    if (child === null) finish()
    return { child, exited, finish, hasExited: false, stopping: false, config, partial: { stdout: '', stderr: '' } }
  }

  private childEnv(port: number, token: string): NodeJS.ProcessEnv {
    const env: NodeJS.ProcessEnv = { ...(this.o.env ?? process.env) }
    delete env['ELECTRON_RUN_AS_NODE'] // some editors set it; the backend must not inherit it
    const origin = this.o.devServerUrl ? new URL(this.o.devServerUrl).origin : INSTALLED_APP_ORIGIN
    if (this.o.platform === 'darwin') env['PATH'] = appendToPath(env['PATH'], macToolDirs(this.o.homeDir ?? homedir()))
    return {
      ...env,
      HEXMIND_HOST: '127.0.0.1',
      HEXMIND_PORT: String(port),
      HEXMIND_API_TOKEN: token,
      HEXMIND_DATA_DIR: join(this.o.userDataDir, 'data'),
      HEXMIND_DATABASE_URL: '', // the database is `hexmind.db` in the data folder, whatever .env says
      HEXMIND_CORS_ORIGINS: JSON.stringify([origin]), // the backend always adds app://hexmind
      PYTHONUNBUFFERED: '1',
      PYTHONUTF8: '1',
      // The bundle ships its own bytecode; never write __pycache__ into the signed (and maybe
      // read-only) app bundle at run time.
      ...(this.o.isPackaged ? { PYTHONDONTWRITEBYTECODE: '1' } : {})
    }
  }

  private watch(generation: number, run: Run, child: ChildHandle, command: BackendCommand): void {
    child.stdout?.on('data', (chunk) => this.output(run, 'stdout', chunk))
    child.stderr?.on('data', (chunk) => this.output(run, 'stderr', chunk))
    child.on('error', (err: Error & { code?: string }) => {
      if (run.hasExited) return
      run.hasExited = true
      run.finish()
      if (run.stopping || generation !== this.generation) return
      const reason =
        err.code === 'ENOENT'
          ? `Command not found: ${command.command}. ${command.command === 'uv' ? 'Install uv (https://docs.astral.sh/uv/) and run npm run setup.' : 'The installation looks incomplete: reinstall the app.'}`
          : `Could not start the backend: ${errorText(err)}`
      this.log(reason)
      this.setStatus('failed', reason)
    })
    child.on('exit', (code, signal) => {
      this.flush(run)
      run.hasExited = true
      run.finish()
      this.log(`the backend exited (${exitText(code, signal)})`)
      if (run.stopping || generation !== this.generation) return
      const wasReady = this.state.phase === 'ready'
      this.setStatus(
        'failed',
        wasReady
          ? `The backend stopped unexpectedly (${exitText(code, signal)}).`
          : `The backend stopped before it was ready (${exitText(code, signal)}).`
      )
    })
  }

  private async waitUntilReady(generation: number, run: Run): Promise<void> {
    const deadline = Date.now() + (this.o.readyTimeoutMs ?? 120_000)
    while (generation === this.generation && !run.hasExited && !run.stopping) {
      if (await this.healthy(run.config)) {
        if (generation !== this.generation || run.hasExited || run.stopping) return
        this.log('the backend answered its health check')
        this.setStatus('ready')
        return
      }
      if (Date.now() >= deadline) {
        this.log('the backend did not answer in time')
        this.setStatus('failed', 'The backend did not answer within 2 minutes.')
        return
      }
      await sleep(POLL_MS)
    }
  }

  private async healthy(config: BackendConfig): Promise<boolean> {
    try {
      const response = await this.doFetch(`${config.url}/api/health`, {
        headers: { Authorization: `Bearer ${config.token}` },
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
      })
      return response.status === 200
    } catch {
      return false // not listening yet
    }
  }

  private async halt(): Promise<void> {
    const run = this.current
    this.generation++ // stops any readiness polling of the old run
    if (!run || run.hasExited || !run.child) return
    run.stopping = true
    const pid = run.child.pid
    if (pid === undefined) return
    const grace = this.o.stopGraceMs ?? 8000
    try {
      if (this.platform === 'win32') {
        await (this.o.taskkill ?? defaultTaskkill)(pid)
      } else {
        const signalGroup = this.o.signalGroup ?? defaultSignalGroup
        signalGroup(pid, 'SIGTERM')
        const exited = await Promise.race([run.exited.then(() => true), sleep(grace).then(() => false)])
        if (!exited) {
          this.log(`the backend did not stop within ${grace / 1000} s: killing it`)
          signalGroup(pid, 'SIGKILL')
        }
      }
    } catch {
      // already gone
    }
    await Promise.race([run.exited, sleep(2000)])
    this.flush(run)
  }

  // ---------- log ----------

  private prepareLog(): void {
    try {
      mkdirSync(join(this.o.userDataDir, 'logs'), { recursive: true })
      if (statSync(this.logPath).size > MAX_LOG_BYTES) renameSync(this.logPath, `${this.logPath}.1`)
    } catch {
      // no log yet, or not writable: logging is best effort
    }
  }

  private output(run: Run, stream: 'stdout' | 'stderr', chunk: Buffer | string): void {
    const lines = (run.partial[stream] + chunk.toString()).split(/\r?\n/)
    run.partial[stream] = lines.pop() ?? ''
    for (const line of lines) this.log(line)
  }

  private flush(run: Run): void {
    for (const stream of ['stdout', 'stderr'] as const) {
      if (run.partial[stream]) this.log(run.partial[stream])
      run.partial[stream] = ''
    }
  }

  /** One line into the file and the in-memory tail, with the access token removed. */
  private log(line: string): void {
    const clean = this.secret ? line.split(this.secret).join('***') : line
    this.tail.push(clean)
    if (this.tail.length > LOG_TAIL_LINES) this.tail.splice(0, this.tail.length - LOG_TAIL_LINES)
    try {
      mkdirSync(join(this.o.userDataDir, 'logs'), { recursive: true })
      appendFileSync(this.logPath, `${clean}\n`)
    } catch {
      // best effort
    }
  }
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function exitText(code: number | null, signal: string | null): string {
  return signal ? `signal ${signal}` : `exit code ${code ?? 'unknown'}`
}
