import type { ReportTotals } from './types'

export const UNKNOWN = 'unknown'

/** 1h 02m 03s, 2m 03s, 9s; "unknown" when it was not recorded. */
export function formatDuration(seconds: number | null): string {
  if (seconds === null) return UNKNOWN
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m ${String(s).padStart(2, '0')}s`
  if (m > 0) return `${m}m ${String(s).padStart(2, '0')}s`
  return `${s}s`
}

export const formatTokens = (value: number | null): string => (value === null ? UNKNOWN : value.toLocaleString('en-US'))

/** The exact decimal text from the backend, with a dollar sign. */
export const formatCost = (cost: string): string => `$${cost}`

/** A group's cost: nothing spent when it made no calls, unknown when none of its calls had a price. */
export function costText(cost: string, calls: number, priced: number, unpriced: number): string {
  if (calls > 0 && priced === 0) return unpriced > 0 ? `${UNKNOWN} (${unpriced} unpriced)` : UNKNOWN
  return unpriced > 0 ? `${formatCost(cost)} (+${unpriced} unpriced)` : formatCost(cost)
}

export function totalCostText(totals: ReportTotals): string {
  const priced = totals.calls - totals.errors - totals.unpriced_calls
  return totals.calls > 0 && priced === 0 ? UNKNOWN : formatCost(totals.cost_usd)
}

export function reportFilename(missionId: string): string {
  return `hex-report-${missionId.replace(/-/g, '').slice(0, 8)}.md`
}
