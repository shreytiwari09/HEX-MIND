import { Download } from 'lucide-react'
import { useEffect, useState } from 'react'

import type { ApiClient } from '../../lib/api'
import { Bars } from '../metrics/Bars'
import { describeError } from './actions'
import {
  costText,
  formatDuration,
  formatTokens,
  reportFilename,
  totalCostText,
  UNKNOWN
} from './reportFormat'
import type { MissionReport } from './types'

interface Props {
  api: ApiClient
  missionId: string
  /** Changes when the mission's state changed, to fetch again. */
  refreshKey: string
}

/**
 * What the mission did, how long it took and what it cost (PRD D94), from recorded data only:
 * a number that was not recorded says "unknown", and calls with no known price are counted.
 */
export function ReportPanel({ api, missionId, refreshKey }: Props) {
  const [report, setReport] = useState<MissionReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    let cancelled = false
    api
      .get<MissionReport>(`/missions/${missionId}/report`)
      .then((r) => {
        if (cancelled) return
        setReport(r)
        setError(null)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeError(err).message)
      })
    return () => {
      cancelled = true
    }
  }, [api, missionId, refreshKey])

  const download = async () => {
    setDownloading(true)
    setDownloadError(null)
    try {
      // Through the same client (and token) as every other call; the browser saves the Blob.
      const text = await api.getText(`/missions/${missionId}/report.md`)
      const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }))
      const link = document.createElement('a')
      link.href = url
      link.download = reportFilename(missionId)
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch (err) {
      setDownloadError(describeError(err).message)
    } finally {
      setDownloading(false)
    }
  }

  if (error) {
    return (
      <p role="alert" className="mission__error">
        Could not load the report: {error}
      </p>
    )
  }
  if (!report) return <p className="mission__muted">Loading the report…</p>

  const { summary: s, totals: t } = report
  const cards: [string, string][] = [
    ['Wall time', formatDuration(s.wall_s)],
    ['Active time', formatDuration(s.active_s)],
    ['Waiting for you', formatDuration(s.waiting_s)],
    ['Paused', formatDuration(s.paused_s)],
    ['Model calls', String(t.calls)],
    ['Tokens in / cached / out', `${formatTokens(t.tokens_in)} / ${formatTokens(t.tokens_cached)} / ${formatTokens(t.tokens_out)}`],
    ['Cost', totalCostText(t)]
  ]
  const timed = report.agents.filter((a) => a.time_s !== null)
  const untimed = report.agents.filter((a) => a.time_s === null && a.source === 'agent')

  return (
    <div className="report">
      <div className="report__head">
        <p className="mission__muted">
          Every figure is read from what was recorded; “{UNKNOWN}” means it was not recorded.
        </p>
        <button type="button" className="button button--small" disabled={downloading} onClick={() => void download()}>
          <Download size={13} aria-hidden="true" /> Download .md
        </button>
      </div>
      {downloadError && (
        <p role="alert" className="mission__error">
          Could not download the report: {downloadError}
        </p>
      )}

      <dl className="report__cards" aria-label="Summary">
        {cards.map(([label, value]) => (
          <div key={label} className="report__card">
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {t.unpriced_calls > 0 && (
        <p className="mission__muted">
          {t.unpriced_calls} call{t.unpriced_calls === 1 ? '' : 's'} had no known price, so the cost leaves{' '}
          {t.unpriced_calls === 1 ? 'it' : 'them'} out.
        </p>
      )}
      <p className="mission__muted">
        Backend up for {formatDuration(s.backend_uptime_s)}; restarts that interrupted this mission:{' '}
        {s.backend_restarts === null ? UNKNOWN : s.backend_restarts}.
      </p>
      {s.notes.map((note) => (
        <p key={note} className="mission__muted">
          {note}
        </p>
      ))}

      <Bars
        title="Working time per agent"
        empty="No agent finished a run yet."
        rows={timed.map((a) => ({ label: a.agent, value: a.time_s ?? 0, text: formatDuration(a.time_s) }))}
      />
      {untimed.length > 0 && (
        <p className="mission__muted">
          Working time is unknown for {untimed.map((a) => a.agent).join(', ')} (no finished run recorded).
        </p>
      )}

      <h4 className="mission__label">Agents</h4>
      <Table
        label="Agents"
        headers={['Agent', 'Persona', 'Time', 'Runs', 'Calls', 'Tokens in', 'Cached', 'Tokens out', 'Cost', 'Files', 'Skills loaded']}
        empty="No agent has run yet."
        rows={report.agents.map((a) => [
          a.source === 'grouped' ? `${a.agent} (calls without an agent id)` : a.agent,
          a.persona ?? UNKNOWN,
          formatDuration(a.time_s),
          a.source === 'grouped' ? UNKNOWN : String(a.runs),
          String(a.calls),
          formatTokens(a.tokens_in),
          formatTokens(a.tokens_cached),
          formatTokens(a.tokens_out),
          costText(a.cost_usd, a.calls, a.priced_calls, a.unpriced_calls),
          String(a.files_changed.length),
          a.skills_loaded.join(', ') || 'none'
        ])}
      />

      <h4 className="mission__label">Features</h4>
      <Table
        label="Features"
        headers={['Feature', 'Persona', 'Outcome', 'Attempts', 'Elapsed', 'Checks', 'Rejected attempts']}
        empty="No features."
        rows={report.features.map((f) => [
          f.title,
          f.persona,
          f.outcome.replace('_', ' '),
          String(f.attempts),
          formatDuration(f.elapsed_s),
          f.checks
            .map(
              (c) =>
                `${c.name} exit ${c.exit_code ?? UNKNOWN} in ${c.duration_ms === null ? UNKNOWN : formatDuration(c.duration_ms / 1000)}`
            )
            .join('; ') || 'none recorded',
          f.rejected
            .map((r) => `#${r.attempt}${r.counted ? '' : ' (outage, not counted)'}: ${r.detail}`)
            .join('; ') || 'none'
        ])}
      />

      <h4 className="mission__label">Milestones</h4>
      <Table
        label="Milestones"
        headers={['Milestone', 'Status', 'Rounds', 'Validator reports', 'Your answers']}
        empty="No milestones."
        rows={report.milestones.map((m) => [
          m.title,
          m.status,
          String(m.rounds),
          m.reports
            .map((r) => `${r.validator} round ${r.round}: ${r.verdict.replace('_', ' ')}, ${r.findings} finding(s), ${r.blocking} blocking`)
            .join('; ') || 'none recorded',
          m.answers.join('; ') || 'none'
        ])}
      />

      <h4 className="mission__label">Models</h4>
      <Table
        label="Models"
        headers={['Model', 'Calls', 'Errors', 'Tokens in', 'Cached', 'Tokens out', 'Cost', 'Median latency', 'Fallbacks']}
        empty="No model calls."
        rows={report.models.map((m) => [
          `${m.provider} · ${m.model}`,
          String(m.calls),
          String(m.errors),
          formatTokens(m.tokens_in),
          formatTokens(m.tokens_cached),
          formatTokens(m.tokens_out),
          costText(m.cost_usd, m.calls, m.priced_calls, m.unpriced_calls),
          m.median_latency_ms === null ? UNKNOWN : `${m.median_latency_ms} ms`,
          String(m.fallbacks)
        ])}
      />

      <h4 className="mission__label">Process</h4>
      <Table
        label="Process"
        headers={['What', 'Count']}
        empty=""
        rows={[
          ['Escalations to a stronger model', String(report.process.escalations)],
          ['Provider fallbacks', String(report.process.provider_fallbacks)],
          ['Key rotations', String(report.process.key_rotations)],
          ['Guardrail triggers', String(report.process.guardrail_triggers)],
          ['Budget warnings', report.process.budget_warnings.join(', ') || '0'],
          ['Rejected attempts (counted)', String(report.process.rejected_attempts)],
          ['Provider outages (not counted)', String(report.process.provider_outages)],
          [
            'Needs you raised',
            Object.entries(report.process.needs_raised)
              .map(([kind, n]) => `${kind} x${n}`)
              .join(', ') || '0'
          ]
        ]}
      />

      <h4 className="mission__label">Changes</h4>
      <p className="mission__muted">
        {report.changes.files.length} file(s), from {report.changes.source}. Apply state:{' '}
        {report.changes.apply_state ?? 'not applied'}.
      </p>
    </div>
  )
}

function Table({
  label,
  headers,
  rows,
  empty
}: {
  label: string
  headers: string[]
  rows: string[][]
  empty: string
}) {
  if (rows.length === 0) return <p className="mission__muted">{empty}</p>
  return (
    <div className="report__scroll">
      <table className="report__table" aria-label={label}>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={`${row[0]}-${i}`}>
              {row.map((cell, j) => (
                <td key={headers[j]}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
