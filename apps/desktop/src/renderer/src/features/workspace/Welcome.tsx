import { Check, FolderOpen, KeyRound, Rocket } from 'lucide-react'
import { useEffect, useState } from 'react'

import { BrandMark } from '../../components/BrandMark'
import type { BackendStatus } from '../../hooks/useBackendHealth'
import type { SystemReadiness } from '../../lib/api'
import type { SystemReadinessState } from './useSystemReadiness'
import { isMac, shortcutLabel } from '../palette/commands'
import type { Workspace } from './useWorkspace'

interface Props {
  status: BackendStatus
  workspace: Workspace
  /** True once at least one model connection exists; null while unknown. */
  hasModels?: boolean | null
  onOpenModels?: () => void
  onStartMission?: () => void
  /** Docker, sandbox images and Git on this computer. */
  system?: SystemReadinessState
  /** Which Git instructions to show; defaults to the platform this window runs on. */
  mac?: boolean
}

export const DOCKER_URL = 'https://www.docker.com/products/docker-desktop/'
export const GIT_URL = 'https://git-scm.com/downloads'

export const PROVIDER_LABELS: Record<string, string> = {
  ollama: 'Ollama (local)',
  groq: 'Groq',
  gemini: 'Gemini'
}

/** "/Users/ana/projects/calc" → "~/projects/calc"; long paths keep their start and end. */
export function shortPath(path: string, max = 64): string {
  const home = path.replace(/^\/(Users|home)\/[^/]+/, '~').replace(/^[A-Z]:\\Users\\[^\\]+/i, '~')
  if (home.length <= max) return home
  const keep = Math.floor((max - 1) / 2)
  return `${home.slice(0, keep)}…${home.slice(home.length - keep)}`
}

export function Welcome({ status, workspace, hasModels = null, onOpenModels, onStartMission, system, mac = isMac }: Props) {
  const connected = status.kind === 'connected'
  const health = connected ? status.health : null
  const providers = health ? Object.values(health.providers) : []
  const project = workspace.project

  const steps = [
    {
      done: hasModels === true,
      icon: KeyRound,
      title: 'Connect a model',
      text: 'Add a key for any provider (free ones work). Auto then picks a model for each agent.',
      action: onOpenModels && { label: 'Models & Keys', run: onOpenModels }
    },
    {
      done: project !== null,
      icon: FolderOpen,
      title: 'Open a project folder',
      text: 'An empty folder for a new app, or an existing project. Agents work in a copy until you apply.',
      action: { label: 'Open folder', run: () => void workspace.pickAndOpen() }
    },
    {
      done: false,
      icon: Rocket,
      title: 'Describe what to build',
      text: 'Start a mission: the PM plans it, the team builds and tests it, you review and apply.',
      action: project && onStartMission ? { label: 'New mission', run: onStartMission } : undefined
    }
  ]

  return (
    <div className="welcome">
      <div className="welcome__hero">
        <BrandMark size={56} />
        <div>
          <h1 className="welcome__title">H.E.X Mind</h1>
          <p className="welcome__subtitle">
            {project ? `${project.name} is open. Pick a file, ask the team in chat, or start a mission.` : 'Your AI software team: describe an idea, and a PM, engineers, QA and security build, test and hand it back.'}
          </p>
        </div>
      </div>

      <div className="welcome__actions">
        <button
          type="button"
          className="button button--primary"
          disabled={!connected}
          title={connected ? undefined : 'Backend is not connected'}
          onClick={() => void workspace.pickAndOpen()}
        >
          <FolderOpen size={16} />
          Open folder
          <kbd className="kbd kbd--on-accent">{shortcutLabel('Mod+O')}</kbd>
        </button>
        <span className="welcome__hint">
          or press <kbd className="kbd">{shortcutLabel('Mod+K')}</kbd> for every command
        </span>
      </div>
      {workspace.error && (
        <p className="welcome__error" role="alert">
          Could not open workspace: {workspace.error}
        </p>
      )}

      {system?.readiness && <SetupSection system={system} readiness={system.readiness} mac={mac} />}

      <section className="welcome__section" aria-label="Get started">
        <h2 className="welcome__heading">Get started</h2>
        <ol className="steps">
          {steps.map((step, i) => (
            <li key={step.title} className="step" data-done={step.done}>
              <span className="step__marker" aria-hidden="true">
                {step.done ? <Check size={14} /> : i + 1}
              </span>
              <div className="step__body">
                <span className="step__title">
                  {step.title}
                  {step.done && <span className="visually-hidden"> (done)</span>}
                </span>
                <span className="step__text">{step.text}</span>
              </div>
              {step.action && !step.done && (
                <button type="button" className="button button--small" disabled={!connected} onClick={step.action.run}>
                  {step.action.label}
                </button>
              )}
            </li>
          ))}
        </ol>
      </section>

      {workspace.recent.length > 0 && (
        <section className="welcome__section" aria-label="Recent workspaces">
          <h2 className="welcome__heading">Recent</h2>
          <ul className="recent">
            {workspace.recent.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  className="recent__item"
                  title={p.workspace_path}
                  onClick={() => void workspace.open(p.workspace_path)}
                >
                  <span className="recent__name">{p.name}</span>
                  <span className="recent__path">{shortPath(p.workspace_path)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="welcome__section" aria-label="Readiness">
        <h2 className="welcome__heading">Readiness</h2>
        <dl className="readiness">
          <ReadinessRow label="Backend" ok={connected} value={health ? `Ready (v${health.version})` : 'Not ready'} />
          <ReadinessRow
            label="Database"
            ok={health?.db === 'ok'}
            value={health ? (health.db === 'ok' ? 'Connected' : 'Unavailable') : 'Unknown'}
          />
          {system?.readiness && <SystemRows system={system} />}
          {providers.map((p) => (
            <ReadinessRow
              key={p.provider}
              label={PROVIDER_LABELS[p.provider] ?? p.provider}
              ok={p.available}
              value={p.available ? p.model : p.configured === false ? 'Not configured' : 'Unavailable'}
              detail={p.detail ?? undefined}
            />
          ))}
        </dl>
      </section>
    </div>
  )
}

function ReadinessRow({
  label,
  ok,
  value,
  detail,
  action
}: {
  label: string
  ok: boolean
  value: string
  detail?: string
  action?: React.ReactNode
}) {
  return (
    <div className="readiness__row">
      <dt>{label}</dt>
      <dd data-ok={ok} title={detail}>
        {value}
        {action}
      </dd>
    </div>
  )
}

/** What is known about the sandbox images: which are missing and what the download is doing. */
function imageStatus(readiness: SystemReadiness) {
  const names = Object.keys(readiness.images)
  const missing = names.filter((name) => !readiness.images[name])
  const pulling = readiness.pull.state === 'pulling'
  const failed = readiness.pull.state === 'failed' && missing.length > 0
  const downloading = `Downloading${readiness.pull.image ? ` ${readiness.pull.image}` : ''}…`
  return { names, missing, pulling, failed, downloading, done: readiness.docker && missing.length === 0 }
}

/** True while Docker, Git or a sandbox image is still missing. */
export function setupIncomplete(readiness: SystemReadiness): boolean {
  return !readiness.docker || !readiness.git || imageStatus(readiness).missing.length > 0
}

/** The first thing a new user sees: what this computer still needs, and how to get it. */
function SetupSection({ system, readiness, mac }: { system: SystemReadinessState; readiness: SystemReadiness; mac: boolean }) {
  if (!setupIncomplete(readiness)) return null
  const images = imageStatus(readiness)
  const dockerInstalled = readiness.docker_installed
  const gitText = mac ? (
    <>
      Keeps track of every change the agents make. Open Terminal and run <code>xcode-select --install</code>, or
      install it from git-scm.com.
    </>
  ) : (
    'Keeps track of every change the agents make. Install Git for Windows.'
  )
  const imagesText = !readiness.docker
    ? 'After Docker is running.'
    : images.pulling
      ? images.downloading
      : images.failed
        ? `Download failed${readiness.pull.message ? `: ${readiness.pull.message}` : '.'}`
        : 'The sandbox needs a few small container images. H.E.X downloads them once.'
  const rows = [
    {
      key: 'docker',
      done: readiness.docker,
      title: 'Docker Desktop',
      text: dockerInstalled
        ? "Installed, but not running. Open it and wait until it says it's running; H.E.X notices within a few seconds."
        : "Runs the code the agents write in a sandbox. Install Docker Desktop, open it, and wait until it says it's running.",
      note: dockerInstalled ? system.dockerStartError : null,
      action: dockerInstalled ? (
        <OpenDockerButton onOpen={system.startDocker} error={system.dockerStartError} />
      ) : (
        <ExternalLink href={DOCKER_URL}>Get Docker Desktop</ExternalLink>
      )
    },
    {
      key: 'git',
      done: readiness.git,
      title: 'Git',
      text: gitText,
      action: <ExternalLink href={GIT_URL}>Get Git</ExternalLink>
    },
    {
      key: 'images',
      done: images.done,
      title: 'Sandbox images',
      text: imagesText,
      action: (
        <button
          type="button"
          className="button button--small"
          disabled={!readiness.docker || images.pulling}
          onClick={system.downloadImages}
        >
          {images.failed ? 'Try again' : 'Download sandbox images'}
        </button>
      )
    }
  ]
  return (
    <section className="welcome__section" aria-label="Set up this computer">
      <h2 className="welcome__heading">Set up this computer</h2>
      <ol className="steps">
        {rows.map((row, i) => (
          <li key={row.key} className="step" data-done={row.done}>
            <span className="step__marker" aria-hidden="true">
              {row.done ? <Check size={14} /> : i + 1}
            </span>
            <div className="step__body">
              <span className="step__title">
                {row.title}
                {row.done && <span className="visually-hidden"> (done)</span>}
              </span>
              <span className="step__text">{row.text}</span>
              {row.note && (
                <span className="step__text" role="alert">
                  {row.note}
                </span>
              )}
            </div>
            {!row.done && row.action}
          </li>
        ))}
      </ol>
      <p className="setup__note">
        H.E.X checks again every few seconds — no need to restart.
        <button type="button" className="button button--small" onClick={system.refresh}>
          Check again
        </button>
      </p>
    </section>
  )
}

/** How long "Starting Docker Desktop…" stays before the button works again. */
const DOCKER_START_WAIT_MS = 60000

function OpenDockerButton({ onOpen, error }: { onOpen: () => void; error: string | null }) {
  const [starting, setStarting] = useState(false)
  useEffect(() => {
    if (!starting) return
    const timer = setTimeout(() => setStarting(false), DOCKER_START_WAIT_MS)
    return () => clearTimeout(timer)
  }, [starting])
  useEffect(() => {
    if (error) setStarting(false)
  }, [error])
  return (
    <button
      type="button"
      className="button button--small"
      disabled={starting}
      onClick={() => {
        setStarting(true)
        onOpen()
      }}
    >
      {starting ? 'Starting Docker Desktop…' : 'Open Docker Desktop'}
    </button>
  )
}

function ExternalLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a className="button button--small" href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  )
}

/** Docker, the sandbox images (with a download button) and Git. */
function SystemRows({ system }: { system: SystemReadinessState }) {
  const { readiness, downloadImages } = system
  if (!readiness) return null
  const { names, missing, pulling, failed, downloading } = imageStatus(readiness)
  const imagesValue = !readiness.docker
    ? 'Needs Docker'
    : pulling
      ? downloading
      : missing.length === 0
        ? 'Downloaded'
        : failed
          ? 'Download failed'
          : `${missing.length} of ${names.length} to download`
  return (
    <>
      <ReadinessRow
        label="Docker"
        ok={readiness.docker}
        value={readiness.docker ? 'Running' : readiness.docker_installed ? 'Installed, not running' : 'Not installed'}
        detail={readiness.docker_error ?? undefined}
      />
      <ReadinessRow
        label="Sandbox images"
        ok={readiness.docker && missing.length === 0}
        value={imagesValue}
        detail={failed ? (readiness.pull.message ?? undefined) : missing.join(', ')}
        action={
          readiness.docker && missing.length > 0 && !pulling ? (
            <button type="button" className="button button--small" onClick={downloadImages}>
              {failed ? 'Try again' : 'Download sandbox images'}
            </button>
          ) : undefined
        }
      />
      {failed && readiness.pull.message && (
        <p className="readiness__note" role="alert">
          {readiness.pull.message}
        </p>
      )}
      <ReadinessRow label="Git" ok={readiness.git} value={readiness.git ? 'Installed' : 'Not installed'} />
    </>
  )
}
