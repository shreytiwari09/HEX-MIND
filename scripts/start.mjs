#!/usr/bin/env node
// Start H.E.X Mind from source: `npm start` opens the desktop app, which starts (and stops) its
// own backend (PRD D92). `npm run backend` (`--backend-only`) starts just the backend for
// developers: it reads the repository .env for its port and token, and the desktop app can attach
// to it with HEXMIND_BACKEND_URL and HEXMIND_API_TOKEN set. Ctrl+C stops what this started.
import { spawn } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const windows = process.platform === 'win32'
const backendOnly = process.argv.includes('--backend-only')

const env = { ...process.env }
delete env.ELECTRON_RUN_AS_NODE // some editors set it; Electron must not run as plain Node
const [command, args] = backendOnly
  ? ['uv', ['--directory', 'apps/backend', 'run', 'python', '-m', 'app']]
  : ['npm', ['run', 'dev']]
const child = spawn(command, args, { cwd: root, stdio: 'inherit', shell: windows, env })

child.on('exit', (code, signal) => process.exit(code ?? (signal ? 1 : 0)))
child.on('error', (err) => {
  console.error(`Could not start ${command}: ${err.message}`)
  process.exit(1)
})
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
