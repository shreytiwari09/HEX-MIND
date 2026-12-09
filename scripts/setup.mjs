#!/usr/bin/env node
// One-time setup for H.E.X Mind on macOS, Windows or Linux: `npm run setup`.
// Checks the tools it needs, creates .env with fresh random secrets (never printed; only
// `npm run backend` reads it, the desktop app starts its own backend with its own token),
// installs the desktop and backend dependencies, and pulls the sandbox images. The database needs
// no step: the backend creates and migrates its SQLite file when it starts. (The app can also
// download the sandbox images itself, from its Welcome screen.)
// Safe to run again: it never overwrites an existing .env.
import { spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const windows = process.platform === 'win32'
// Keep in sync with `sandbox_images` in apps/backend/app/config.py (the backend's own list,
// which the Welcome screen's readiness check and download button use).
const SANDBOX_IMAGES = ['node:22-alpine', 'python:3.11-slim']
const skipImages = process.argv.includes('--skip-images')

const say = (text) => console.log(`\x1b[36m›\x1b[0m ${text}`)
const ok = (text) => console.log(`\x1b[32m✓\x1b[0m ${text}`)
function fail(text, help) {
  console.error(`\x1b[31m✗ ${text}\x1b[0m`)
  if (help) console.error(`  ${help}`)
  process.exit(1)
}

function run(command, args, { quiet = false, cwd = root } = {}) {
  const result = spawnSync(command, args, { cwd, stdio: quiet ? 'pipe' : 'inherit', shell: windows, encoding: 'utf8' })
  return result.status === 0 ? (result.stdout ?? '').trim() || 'ok' : null
}

// ---------- 1. Tools ----------
const [major, minor] = process.versions.node.split('.').map(Number)
if (major < 20 || (major === 20 && minor < 12)) fail(`Node.js ${process.versions.node} is too old`, 'Install Node.js 20.12 or newer: https://nodejs.org')
ok(`Node.js ${process.versions.node}`)
if (!run('git', ['--version'], { quiet: true })) fail('Git is not installed', 'Install it from https://git-scm.com/downloads')
ok('Git')
if (!run('uv', ['--version'], { quiet: true }))
  fail('uv (the Python tool H.E.X uses) is not installed', 'Install it: https://docs.astral.sh/uv/getting-started/installation/ then run this again')
ok('uv')
if (!run('docker', ['info', '--format', '{{.ServerVersion}}'], { quiet: true }))
  fail('Docker is not running', 'Install Docker Desktop (https://www.docker.com/products/docker-desktop/), start it, then run this again')
ok('Docker')

// ---------- 2. .env with fresh secrets ----------
const envPath = join(root, '.env')
if (existsSync(envPath)) {
  ok('.env already exists (left unchanged)')
} else {
  const token = randomBytes(32).toString('base64url')
  const env = readFileSync(join(root, '.env.example'), 'utf8')
    .replace(/^HEXMIND_API_TOKEN=.*$/m, `HEXMIND_API_TOKEN=${token}`)
  writeFileSync(envPath, env, { mode: 0o600 })
  ok('Created .env with a new access token (add model keys in the app, not here)')
}

// ---------- 3. Dependencies ----------
say('Installing the desktop app (npm)…')
if (!run('npm', ['install', '--no-audit', '--no-fund'])) fail('npm install failed (see above)')
ok('Desktop dependencies')
say('Installing the backend (Python, through uv)…')
if (!run('uv', ['--directory', 'apps/backend', 'sync'])) fail('uv sync failed (see above)')
ok('Backend dependencies')

// ---------- 4. Sandbox images ----------
// (There is no database step: the backend creates and migrates its SQLite file at startup.)
if (!skipImages) {
  for (const image of SANDBOX_IMAGES) {
    say(`Pulling sandbox image ${image}…`)
    if (!run('docker', ['pull', '-q', image])) fail(`Could not pull ${image}`)
  }
  ok('Sandbox images')
}

console.log(`
\x1b[1mH.E.X Mind is set up.\x1b[0m
  Start it:            npm start   (the app starts its own backend)
  Build an installer:  npm run package
  Add a model key:     in the app, Models & Keys → Connections (free Groq or Gemini keys work)
`)
