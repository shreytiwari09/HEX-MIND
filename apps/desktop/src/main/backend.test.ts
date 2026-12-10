import { EventEmitter } from 'node:events'
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { BackendStatus } from '../preload/api'
import {
  BackendManager,
  resolveBackendCommand,
  type BackendManagerOptions,
  type ChildHandle,
  type SpawnOptions
} from './backend'

class FakeChild extends EventEmitter implements ChildHandle {
  pid = 4242
  stdout = new EventEmitter()
  stderr = new EventEmitter()
  signals: string[] = []
  kill(signal?: NodeJS.Signals): boolean {
    this.signals.push(signal ?? 'SIGTERM')
    return true
  }
  exit(code: number | null, signal: string | null = null): void {
    this.emit('exit', code, signal)
  }
}

interface Harness {
  manager: BackendManager
  children: FakeChild[]
  spawned: { command: string; args: string[]; options: SpawnOptions }[]
  fetch: ReturnType<typeof vi.fn>
  statuses: BackendStatus[]
  groupSignals: [number, string][]
  taskkills: number[]
  dir: string
  /** The next health answer(s); default: the backend is not listening. */
  health: { status: number } | 'down'
}

let dir: string
let ports: number[]
let tokens: string[]

function harness(overrides: Partial<BackendManagerOptions> = {}): Harness {
  const h = {
    children: [] as FakeChild[],
    spawned: [] as Harness['spawned'],
    statuses: [] as BackendStatus[],
    groupSignals: [] as [number, string][],
    taskkills: [] as number[],
    dir,
    health: 'down'
  } as Harness
  h.fetch = vi.fn(async () => {
    if (h.health === 'down') throw new TypeError('fetch failed')
    return new Response('{}', { status: h.health.status })
  })
  h.manager = new BackendManager({
    isPackaged: false,
    platform: 'darwin',
    appPath: '/repo/apps/desktop',
    resourcesPath: '/Applications/H.E.X Mind.app/Contents/Resources',
    userDataDir: dir,
    devServerUrl: 'http://localhost:5173/',
    env: { PATH: '/usr/bin', ELECTRON_RUN_AS_NODE: '1' },
    spawn: (command, args, options) => {
      const child = new FakeChild()
      h.children.push(child)
      h.spawned.push({ command, args, options })
      return child
    },
    fetch: h.fetch as unknown as typeof fetch,
    pickPort: async () => ports.shift() ?? 50000,
    randomToken: () => tokens.shift() ?? 'tok-fallback',
    signalGroup: (pid, signal) => {
      h.groupSignals.push([pid, signal])
    },
    taskkill: async (pid) => {
      h.taskkills.push(pid)
    },
    ...overrides
  })
  h.manager.onStatus((s) => h.statuses.push(s))
  return h
}

/** Let the manager's polling run for a while (fake timers). */
const settle = (ms = 600) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
  dir = mkdtempSync(join(tmpdir(), 'hex-backend-'))
  ports = [51001, 51002, 51003]
  tokens = ['token-one-aaaaaaaaaaaaaaaa', 'token-two-bbbbbbbbbbbbbbbb']
})

afterEach(() => {
  vi.useRealTimers()
  rmSync(dir, { recursive: true, force: true })
})

describe('resolveBackendCommand', () => {
  const base = { appPath: '/repo/apps/desktop', resourcesPath: '/res', platform: 'darwin' as const }

  it('runs uv in apps/backend from source', () => {
    const c = resolveBackendCommand({ ...base, isPackaged: false })
    expect(c.command).toBe('uv')
    expect(c.args).toEqual(['--directory', join('/repo', 'apps', 'backend'), 'run', 'python', '-m', 'app'])
    expect(c.cwd).toBe('/repo')
  })

  it('runs the bundled Python when packaged', () => {
    expect(resolveBackendCommand({ ...base, isPackaged: true })).toEqual({
      command: join('/res', 'python', 'bin', 'python3'),
      args: ['-m', 'app'],
      cwd: join('/res', 'backend')
    })
    expect(resolveBackendCommand({ ...base, isPackaged: true, platform: 'win32' }).command).toBe(
      join('/res', 'python', 'python.exe')
    )
  })
})

describe('BackendManager', () => {
  it('becomes ready when the health check answers 200, and hands out url and token', async () => {
    const h = harness()
    const started = h.manager.start()
    await settle(1200) // the backend is not listening yet
    expect(h.manager.status.phase).toBe('starting')
    expect(h.manager.config.token).toBeNull()

    h.health = { status: 200 }
    await settle()
    await started

    expect(h.statuses.map((s) => s.phase)).toEqual(['starting', 'ready'])
    expect(h.manager.config).toEqual({ url: 'http://127.0.0.1:51001', token: 'token-one-aaaaaaaaaaaaaaaa' })
    expect(h.fetch).toHaveBeenLastCalledWith(
      'http://127.0.0.1:51001/api/health',
      expect.objectContaining({ headers: { Authorization: 'Bearer token-one-aaaaaaaaaaaaaaaa' } })
    )
  })

  it('starts the backend with its own port, token, data folder and CORS origin', () => {
    const h = harness()
    void h.manager.start()
    return vi.advanceTimersByTimeAsync(10).then(() => {
      const { command, options } = h.spawned[0]!
      expect(command).toBe('uv')
      expect(options.detached).toBe(true)
      expect(options.cwd).toBe('/repo')
      expect(options.env).toMatchObject({
        HEXMIND_HOST: '127.0.0.1',
        HEXMIND_PORT: '51001',
        HEXMIND_API_TOKEN: 'token-one-aaaaaaaaaaaaaaaa',
        HEXMIND_DATA_DIR: join(dir, 'data'),
        HEXMIND_CORS_ORIGINS: '["http://localhost:5173"]'
      })
      expect(options.env['PATH']).toMatch(/^\/usr\/bin:/)
      expect(options.env['ELECTRON_RUN_AS_NODE']).toBeUndefined()
      expect(options.env['PYTHONDONTWRITEBYTECODE']).toBeUndefined()
    })
  })

  it('on macOS appends the usual Docker and Homebrew folders to a short PATH, in order, once', async () => {
    const h = harness({ homeDir: '/Users/ana' })
    void h.manager.start()
    await settle(10)
    expect(h.spawned[0]!.options.env['PATH']).toBe(
      '/usr/bin:/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:/Users/ana/.docker/bin'
    )
  })

  it('on macOS keeps the user PATH first and adds no folder twice', async () => {
    const h = harness({
      homeDir: '/Users/ana',
      env: { PATH: '/opt/homebrew/bin:/usr/bin:/usr/local/bin' }
    })
    void h.manager.start()
    await settle(10)
    expect(h.spawned[0]!.options.env['PATH']).toBe(
      '/opt/homebrew/bin:/usr/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/Users/ana/.docker/bin'
    )
  })

  it('on Windows leaves PATH alone', async () => {
    const h = harness({ platform: 'win32', env: { PATH: 'C:\\Windows;C:\\Windows\\System32' } })
    void h.manager.start()
    await settle(10)
    expect(h.spawned[0]!.options.env['PATH']).toBe('C:\\Windows;C:\\Windows\\System32')
  })

  it('allows the app:// origin when packaged and does not detach on Windows', async () => {
    const h = harness({ isPackaged: true, devServerUrl: undefined, platform: 'win32' })
    void h.manager.start()
    await settle(10)
    expect(h.spawned[0]!.options.env['HEXMIND_CORS_ORIGINS']).toBe('["app://hexmind"]')
    expect(h.spawned[0]!.options.detached).toBe(false)
    // the bundled Python must not write bytecode into the signed app
    expect(h.spawned[0]!.options.env['PYTHONDONTWRITEBYTECODE']).toBe('1')
  })

  it('fails with the exit code and the last log lines when the child exits before ready', async () => {
    const h = harness()
    const started = h.manager.start()
    await settle(10)
    h.children[0]!.stderr.emit('data', 'Traceback (most recent call last):\nValueError: bad config\n')
    h.children[0]!.exit(1)
    await settle()
    await started

    const status = h.manager.status
    expect(status.phase).toBe('failed')
    expect(status.reason).toBe('The backend stopped before it was ready (exit code 1).')
    expect(status.logTail).toContain('ValueError: bad config')
    expect(h.manager.config.token).toBeNull()
  })

  it('fails when the backend does not answer within the time limit', async () => {
    const h = harness()
    const started = h.manager.start()
    await vi.advanceTimersByTimeAsync(121_000)
    await started

    expect(h.manager.status.phase).toBe('failed')
    expect(h.manager.status.reason).toBe('The backend did not answer within 2 minutes.')
  })

  it('says when the command is not found', async () => {
    const h = harness()
    void h.manager.start()
    await settle(10)
    h.children[0]!.emit('error', Object.assign(new Error('spawn uv ENOENT'), { code: 'ENOENT' }))
    await settle()

    expect(h.manager.status.phase).toBe('failed')
    expect(h.manager.status.reason).toMatch(/^Command not found: uv\./)
  })

  it('fails (and does not restart by itself) when the backend stops after it was ready', async () => {
    const h = harness()
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started
    expect(h.manager.status.phase).toBe('ready')

    h.children[0]!.exit(null, 'SIGKILL')
    await settle(5000)

    expect(h.manager.status.phase).toBe('failed')
    expect(h.manager.status.reason).toBe('The backend stopped unexpectedly (signal SIGKILL).')
    expect(h.spawned).toHaveLength(1)
  })

  it('restart stops the old backend and starts a new one with a new port and token', async () => {
    const h = harness()
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started
    const first = h.manager.config

    const restarted = h.manager.restart()
    await settle(10)
    expect(h.groupSignals).toEqual([[4242, 'SIGTERM']])
    h.children[0]!.exit(0)
    await settle()
    await restarted

    expect(h.spawned).toHaveLength(2)
    expect(h.manager.config).toEqual({ url: 'http://127.0.0.1:51002', token: 'token-two-bbbbbbbbbbbbbbbb' })
    expect(h.manager.config).not.toEqual(first)
    // Stopping the old one on purpose is not reported as a failure.
    expect(h.statuses.map((s) => s.phase)).toEqual(['starting', 'ready', 'starting', 'ready'])
  })

  it('stops with SIGTERM to the process group, then SIGKILL after the grace period', async () => {
    const h = harness({ stopGraceMs: 8000 })
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started

    const stopped = h.manager.stop()
    await settle(100)
    expect(h.groupSignals).toEqual([[4242, 'SIGTERM']])
    await vi.advanceTimersByTimeAsync(8000)
    expect(h.groupSignals).toEqual([
      [4242, 'SIGTERM'],
      [4242, 'SIGKILL']
    ])
    h.children[0]!.exit(null, 'SIGKILL')
    await settle()
    await stopped
  })

  it('does not send SIGKILL when the backend exits after SIGTERM', async () => {
    const h = harness()
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started

    const stopped = h.manager.stop()
    await settle(10)
    h.children[0]!.exit(0)
    await vi.advanceTimersByTimeAsync(20_000)
    await stopped

    expect(h.groupSignals).toEqual([[4242, 'SIGTERM']])
    expect(h.manager.status.phase).toBe('ready') // an ordered stop is not a failure
  })

  it('stops the whole tree with taskkill /T /F on Windows', async () => {
    const h = harness({ platform: 'win32' })
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started

    const stopped = h.manager.stop()
    await settle(10)
    h.children[0]!.exit(1)
    await settle()
    await stopped

    expect(h.taskkills).toEqual([4242])
    expect(h.groupSignals).toEqual([])
  })

  it('killNow kills the process group at once on posix and uses taskkill on Windows', async () => {
    const sync: number[] = []
    const posix = harness()
    void posix.manager.start()
    await settle(10)
    posix.manager.killNow()
    expect(posix.groupSignals).toEqual([[4242, 'SIGKILL']])

    const win = harness({ platform: 'win32', taskkillSync: (pid) => void sync.push(pid) })
    void win.manager.start()
    await settle(10)
    win.manager.killNow()
    expect(sync).toEqual([4242])
  })

  it('attaches to a backend named in the environment without starting one', async () => {
    const h = harness({ env: { HEXMIND_BACKEND_URL: 'http://127.0.0.1:8765/', HEXMIND_API_TOKEN: 'dev-token-1234567890' } })
    h.health = { status: 200 }
    const started = h.manager.start()
    await settle()
    await started

    expect(h.spawned).toHaveLength(0)
    expect(h.manager.status.phase).toBe('ready')
    expect(h.manager.config).toEqual({ url: 'http://127.0.0.1:8765', token: 'dev-token-1234567890' })

    await h.manager.stop() // nothing to kill
    expect(h.groupSignals).toEqual([])
  })

  it('fails in attach mode when that backend does not answer', async () => {
    const h = harness({
      env: { HEXMIND_BACKEND_URL: 'http://127.0.0.1:8765', HEXMIND_API_TOKEN: 'dev-token-1234567890' },
      readyTimeoutMs: 3000
    })
    const started = h.manager.start()
    await vi.advanceTimersByTimeAsync(4000)
    await started
    expect(h.manager.status.phase).toBe('failed')
  })

  describe('log file', () => {
    it('keeps the output, never the access token', async () => {
      const h = harness()
      void h.manager.start()
      await settle(10)
      const token = 'token-one-aaaaaaaaaaaaaaaa'
      h.children[0]!.stdout.emit('data', 'INFO started\n')
      // the token is split across two chunks and must still be removed
      h.children[0]!.stderr.emit('data', 'auth header was Bearer token-one-aa')
      h.children[0]!.stderr.emit('data', 'aaaaaaaaaaaaaa\n')
      h.children[0]!.exit(1)
      await settle()

      const text = readFileSync(h.manager.logFile, 'utf8')
      expect(text).toContain('INFO started')
      expect(text).toContain('auth header was Bearer ***')
      expect(text).not.toContain(token)
      expect(h.manager.status.logTail.join('\n')).not.toContain(token)
      expect(h.manager.logFile).toBe(join(dir, 'logs', 'backend.log'))
    })

    it('keeps only the last 200 lines for the screen', async () => {
      const h = harness()
      void h.manager.start()
      await settle(10)
      const lines = Array.from({ length: 300 }, (_, i) => `line ${i}`).join('\n') + '\n'
      h.children[0]!.stdout.emit('data', lines)
      h.children[0]!.exit(1)
      await settle()

      const tail = h.manager.status.logTail
      expect(tail).toHaveLength(200)
      expect(tail.at(-2)).toBe('line 299')
    })

    it('moves a log over 5 MB aside at the start', async () => {
      const logs = join(dir, 'logs')
      const h = harness()
      void h.manager.start() // creates the folder
      await settle(10)
      h.manager.killNow()
      writeFileSync(join(logs, 'backend.log'), Buffer.alloc(5 * 1024 * 1024 + 1))

      const again = harness()
      void again.manager.start()
      await settle(10)

      expect(statSync(join(logs, 'backend.log.1')).size).toBe(5 * 1024 * 1024 + 1)
      expect(existsSync(join(logs, 'backend.log'))).toBe(true)
      expect(statSync(join(logs, 'backend.log')).size).toBeLessThan(1000)
    })
  })
})
