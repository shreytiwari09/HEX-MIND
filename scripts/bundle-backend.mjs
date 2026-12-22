#!/usr/bin/env node
/**
 * Builds the backend bundle the installer ships (PRD D93): a relocatable Python, the locked
 * dependencies installed into it, and the backend code.
 *
 *   apps/desktop/build/bundle/python    the interpreter (uv's python-build-standalone) + libraries
 *   apps/desktop/build/bundle/backend   `app/`, `alembic/`, `alembic.ini` (the working folder)
 *
 * electron-builder copies both folders into the app's resources (electron-builder.yml,
 * `extraResources`); `apps/desktop/src/main/backend.ts` starts `<resources>/python` running
 * `-m app` in `<resources>/backend`. Run by `npm run package` before electron-builder. It only
 * needs `uv` and a network connection for the first download of the interpreter and the wheels.
 * Never reads `.env`: the self-test at the end runs with a clean environment.
 */
import { spawnSync } from 'node:child_process'
import {
  chmodSync,
  cpSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  realpathSync,
  rmSync
} from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

/** The Python minor version that ships. The newest patch release is installed. Keep it inside
 * `requires-python` of apps/backend/pyproject.toml and the version the tests run on. */
const PYTHON_VERSION = '3.12'

const WINDOWS = process.platform === 'win32'
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const BACKEND_SRC = join(ROOT, 'apps', 'backend')
const BUNDLE = join(ROOT, 'apps', 'desktop', 'build', 'bundle')
const PYTHON_DIR = join(BUNDLE, 'python')
const BACKEND_DIR = join(BUNDLE, 'backend')

function step(text) {
  console.log(`\n== ${text}`)
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { stdio: 'inherit', ...options })
  if (result.error) throw new Error(`${command}: ${result.error.message}`)
  if (result.status !== 0) throw new Error(`${command} ${args.join(' ')} exited with ${result.status}`)
}

function output(command, args, options = {}) {
  const result = spawnSync(command, args, { encoding: 'utf8', ...options })
  if (result.error) throw new Error(`${command}: ${result.error.message}`)
  if (result.status !== 0) {
    throw new Error(`${command} ${args.join(' ')} exited with ${result.status}\n${result.stderr}`)
  }
  return result.stdout.trim()
}

function bundledPythonPath() {
  return WINDOWS ? join(PYTHON_DIR, 'python.exe') : join(PYTHON_DIR, 'bin', 'python3')
}

function pythonInfo(python, expression) {
  return output(python, ['-c', `import sys, sysconfig; print(${expression})`], { cwd: tmpdir() })
}

/** uv's own copy of the interpreter, not a project virtual environment. */
function findManagedInterpreter() {
  const scratch = mkdtempSync(join(tmpdir(), 'hexmind-uv-'))
  try {
    // Run outside the repository so no project environment is picked up.
    const exe = output('uv', ['python', 'find', '--no-project', '--managed-python', PYTHON_VERSION], {
      cwd: scratch
    })
    return output(exe, ['-c', 'import sys; print(sys.base_prefix)'], { cwd: scratch })
  } finally {
    rmSync(scratch, { recursive: true, force: true })
  }
}

function remove(path) {
  rmSync(path, { recursive: true, force: true })
}

function removeAll(root, names) {
  for (const name of names) remove(join(root, name))
}

/** Calls `visit(path, name)` for every directory below `root`, depth first, without following
 * symlinks; a visit that returns false is not entered. */
function walk(root, visit) {
  for (const entry of readdirSync(root, { withFileTypes: true })) {
    const full = join(root, entry.name)
    if (entry.isSymbolicLink()) continue
    if (entry.isDirectory()) {
      if (visit(full, entry.name) !== false) walk(full, visit)
    }
  }
}

function removeDirsNamed(root, name) {
  walk(root, (full, entryName) => {
    if (entryName === name) {
      remove(full)
      return false
    }
  })
}

/** What an installed app never needs: tests, IDLE, Tk, build headers, docs, scripts that point
 * at this machine's paths, and the byte-code the interpreter shipped with (recompiled below). */
function pruneInterpreter(stdlib) {
  removeAll(stdlib, ['test', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'turtle.py'])
  removeDirsNamed(PYTHON_DIR, '__pycache__')
  if (WINDOWS) {
    removeAll(PYTHON_DIR, ['Scripts', 'include', 'libs', 'tcl', 'Doc'])
    for (const name of readdirSync(join(PYTHON_DIR, 'DLLs'))) {
      if (/^(_tkinter|tcl|tk)/i.test(name)) remove(join(PYTHON_DIR, 'DLLs', name))
    }
    return
  }
  removeAll(PYTHON_DIR, ['include', 'share', 'BUILD'])
  const lib = join(PYTHON_DIR, 'lib')
  for (const name of readdirSync(lib)) {
    if (/^(lib)?(tcl|tk|itcl|thread)/i.test(name)) remove(join(lib, name)) // Tcl/Tk for tkinter
    if (/^libpython.*\.(dylib|a)$/.test(name)) remove(join(lib, name)) // for programs that embed Python
    if (name === 'pkgconfig') remove(join(lib, name))
  }
  for (const name of readdirSync(stdlib)) {
    if (name.startsWith('config-')) remove(join(stdlib, name)) // static library for embedding
  }
  const dynload = join(stdlib, 'lib-dynload')
  for (const name of readdirSync(dynload)) {
    if (name.startsWith('_tkinter')) remove(join(dynload, name))
  }
  // Scripts such as `pip` and `idle` start with this machine's absolute path: keep only Python.
  const bin = join(PYTHON_DIR, 'bin')
  for (const name of readdirSync(bin)) {
    if (!/^python/.test(name) || name.endsWith('-config')) remove(join(bin, name))
  }
}

function copyBackendCode() {
  mkdirSync(BACKEND_DIR, { recursive: true })
  const keep = (source) => {
    const name = basename(source)
    return name !== '__pycache__' && !name.endsWith('.pyc') && name !== '.DS_Store' && name !== 'tests'
  }
  // The experiments screen reads app/evaluation/mission_benchmark and benchmarks (about 330 KB), so
  // the whole package ships.
  cpSync(join(BACKEND_SRC, 'app'), join(BACKEND_DIR, 'app'), { recursive: true, filter: keep })
  cpSync(join(BACKEND_SRC, 'alembic'), join(BACKEND_DIR, 'alembic'), { recursive: true, filter: keep })
  cpSync(join(BACKEND_SRC, 'alembic.ini'), join(BACKEND_DIR, 'alembic.ini'))
}

/** Total size in bytes of the files below `root` (symlinks counted as themselves). */
function sizeOf(root) {
  let total = 0
  for (const entry of readdirSync(root, { withFileTypes: true })) {
    const full = join(root, entry.name)
    if (entry.isDirectory()) total += sizeOf(full)
    else total += lstatSync(full).size
  }
  return total
}

function megabytes(bytes) {
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** Files that must never end up in an installer. */
function assertClean(root) {
  const forbidden = new Set(['.env', '.claude', '.agents', '.venv', 'tests'])
  const found = []
  walk(root, (full, name) => {
    if (forbidden.has(name)) found.push(full)
  })
  for (const name of ['.env']) {
    if (existsSync(join(root, name))) found.push(join(root, name))
  }
  if (found.length) throw new Error(`the bundle holds files that must not ship:\n${found.join('\n')}`)
}

function main() {
  const started = Date.now()
  step(`Python ${PYTHON_VERSION} from uv`)
  run('uv', ['python', 'install', PYTHON_VERSION])
  // The real folder: uv may return a link to it, and copying a link would ship only the link.
  const source = realpathSync(findManagedInterpreter())
  console.log(`interpreter: ${source}`)

  step('Copy the interpreter')
  remove(BUNDLE)
  mkdirSync(BUNDLE, { recursive: true })
  cpSync(source, PYTHON_DIR, { recursive: true, verbatimSymlinks: true })
  const python = bundledPythonPath()
  if (!WINDOWS) chmodSync(python, 0o755)
  const stdlib = pythonInfo(python, "sysconfig.get_paths()['stdlib']")
  const sitePackages = pythonInfo(python, "sysconfig.get_paths()['purelib']")
  pruneInterpreter(stdlib)
  const prefix = pythonInfo(python, 'sys.prefix')
  if (resolve(prefix) !== resolve(PYTHON_DIR)) {
    throw new Error(`the copied interpreter is not relocatable: sys.prefix is ${prefix}`)
  }
  output(python, ['-c', 'import ssl, sqlite3, ctypes, zlib, hashlib'], { cwd: tmpdir() })
  console.log(`relocatable: sys.prefix = ${prefix}`)

  step('Install the locked dependencies')
  const scratch = mkdtempSync(join(tmpdir(), 'hexmind-bundle-'))
  try {
    const requirements = join(scratch, 'requirements.txt')
    run(
      'uv',
      ['export', '--frozen', '--no-dev', '--no-hashes', '--no-emit-project', '--no-header', '--output-file', requirements],
      { cwd: BACKEND_SRC }
    )
    // Wheels only: nothing is compiled on the build machine, and users never need a compiler.
    run('uv', [
      'pip', 'install', '--python', python, '--break-system-packages', '--no-cache',
      '--only-binary', ':all:', '-r', requirements
    ])
  } finally {
    remove(scratch)
  }
  // Console scripts written by the installer (`uvicorn`, `alembic`, ...) name this machine's path.
  const bin = WINDOWS ? join(PYTHON_DIR, 'Scripts') : join(PYTHON_DIR, 'bin')
  if (existsSync(bin)) {
    for (const name of readdirSync(bin)) {
      if (!/^python/.test(name)) remove(join(bin, name))
    }
  }
  // pip and setuptools were only there to install; nothing at run time imports them.
  for (const name of readdirSync(sitePackages)) {
    if (/^(pip|setuptools|pkg_resources|_distutils_hack|distutils-precedence)/i.test(name)) {
      remove(join(sitePackages, name))
    }
  }
  removeDirsNamed(sitePackages, '__pycache__')
  // Libraries ship their own test suites, and fastapi ships a folder for coding agents.
  removeDirsNamed(sitePackages, 'tests')
  removeDirsNamed(sitePackages, '.agents')

  step('Copy the backend code')
  copyBackendCode()

  step('Compile to byte-code')
  // `unchecked-hash`: the files never change after install, so the byte-code is not re-checked
  // against file times (copying into the installer changes them).
  const compile = (target) =>
    spawnSync(python, ['-m', 'compileall', '-q', '-j', '0', '--invalidation-mode', 'unchecked-hash', target], {
      stdio: 'inherit',
      cwd: tmpdir()
    })
  for (const target of [BACKEND_DIR, sitePackages, stdlib]) {
    // Some libraries ship test files that are not valid Python 3: they are never imported.
    const result = compile(target)
    if (result.status !== 0) console.warn(`compileall reported files it could not compile in ${target}`)
  }

  assertClean(BUNDLE)

  step('Self-test of the bundle (python -m app --check)')
  const env = {
    PATH: WINDOWS ? process.env.PATH ?? '' : '/usr/bin:/bin',
    HEXMIND_API_TOKEN: 'bundle-check-token-0123456789',
    PYTHONDONTWRITEBYTECODE: '1' // the check must not change the bundle
  }
  if (WINDOWS) Object.assign(env, { SystemRoot: process.env.SystemRoot ?? '', TEMP: process.env.TEMP ?? '' })
  else env.HOME = process.env.HOME ?? '/'
  env.HEXMIND_DATA_DIR = mkdtempSync(join(tmpdir(), 'hexmind-check-data-'))
  try {
    const result = spawnSync(python, ['-m', 'app', '--check'], {
      cwd: BACKEND_DIR,
      env,
      encoding: 'utf8'
    })
    if (result.status !== 0 || result.stdout.trim() !== 'ok') {
      throw new Error(`the bundled backend failed its self-test:\n${result.stdout}\n${result.stderr}`)
    }
    console.log('self-test: ok')
  } finally {
    remove(env.HEXMIND_DATA_DIR)
  }

  step('Sizes')
  console.log(`python (all)     ${megabytes(sizeOf(PYTHON_DIR))}`)
  console.log(`  site-packages  ${megabytes(sizeOf(sitePackages))}`)
  console.log(`backend          ${megabytes(sizeOf(BACKEND_DIR))}`)
  console.log(`bundle total     ${megabytes(sizeOf(BUNDLE))}`)
  console.log(`done in ${((Date.now() - started) / 1000).toFixed(1)} s`)
}

try {
  main()
} catch (error) {
  console.error(`\nbundle-backend failed: ${error.message}`)
  process.exit(1)
}
