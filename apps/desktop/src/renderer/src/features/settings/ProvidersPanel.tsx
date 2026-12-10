import { RefreshCw, TriangleAlert } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { EmptyState } from '../../components/EmptyState'
import type { ApiClient, LlmTestResult, ProvidersInfo } from '../../lib/api'
import { PROVIDER_LABELS } from '../workspace/Welcome'

interface Props {
  api: ApiClient
  /** Opens Models & Keys, where connections (NVIDIA, OpenRouter, any OpenAI-compatible key…) live. */
  onOpenModels?: () => void
}

/** The fallback providers (Groq, Gemini, Ollama from `.env`): policy order, health, quota cooldowns
 * and a one-call test. They serve only team members with no model chosen in Models & Keys, where
 * every other connection lives. Keys are never shown here. */
export function ProvidersPanel({ api, onOpenModels }: Props) {
  const [info, setInfo] = useState<ProvidersInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tests, setTests] = useState<Record<string, LlmTestResult | 'running'>>({})

  const load = useCallback(async () => {
    try {
      setInfo(await api.get<ProvidersInfo>('/providers'))
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }, [api])

  useEffect(() => {
    void load()
  }, [load])

  const test = async (name: string) => {
    setTests((t) => ({ ...t, [name]: 'running' }))
    try {
      const result = await api.post<LlmTestResult>(`/providers/${name}/test`)
      setTests((t) => ({ ...t, [name]: result }))
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setTests((t) => ({
        ...t,
        [name]: { provider: name, model: '', content: null, latency_ms: 0, input_tokens: null, output_tokens: null, error: message }
      }))
    }
    void load()
  }

  return (
    <section className="persona-editor" aria-label="Fallback models">
      <h2 className="mission__title">Fallback models</h2>
      {error ? (
        <EmptyState compact title="Could not load providers" icon={TriangleAlert} action={{ label: 'Try again', onClick: () => void load() }}>
          {error}
        </EmptyState>
      ) : !info ? (
        <EmptyState compact title="Loading…" />
      ) : (
        <div className="providers">
          <p className="mission__muted">
            Used only by team members with no model chosen. Your connections (NVIDIA, Token Harbor,
            OpenRouter and any other key) and each member&apos;s models are in <strong>Models &amp; Keys</strong>.
          </p>
          <div className="providers__actions">
            {onOpenModels && (
              <button type="button" className="button button--small" onClick={onOpenModels}>
                Open Models &amp; Keys
              </button>
            )}
            <button type="button" className="icon-button" aria-label="Refresh providers" title="Refresh" onClick={() => void load()}>
              <RefreshCw size={14} />
            </button>
          </div>
          <p className="providers__order">
            Order: {info.order.map((n) => PROVIDER_LABELS[n] ?? n).join(' → ')}
          </p>
          <ul className="providers__list">
            {Object.entries(info.providers).map(([name, p]) => {
              const result = tests[name]
              const state = p.cooldown_s > 0 ? 'cooldown' : p.health.available ? 'ready' : p.health.configured === false ? 'missing' : 'down'
              return (
                <li key={name} className="provider" data-state={state}>
                  <div className="provider__head">
                    <span className="status-dot" aria-hidden="true" />
                    <span className="provider__name">{PROVIDER_LABELS[name] ?? name}</span>
                    <span className="provider__model mono">{p.health.model}</span>
                  </div>
                  <div className="provider__detail">
                    {state === 'ready' && 'Key set'}
                    {state === 'missing' && (p.health.detail ?? 'Not configured')}
                    {state === 'down' && (p.health.detail ?? 'Unavailable')}
                    {state === 'cooldown' && `Skipped for ${p.cooldown_s}s: ${p.cooldown_reason}`}
                  </div>
                  {Object.keys(p.rate_limit).length > 0 && (
                    <div className="provider__limits mono" title="Latest rate-limit headers from the provider">
                      {Object.entries(p.rate_limit)
                        .filter(([k]) => k.startsWith('remaining'))
                        .map(([k, v]) => `${k.replace('remaining-', '')}: ${v}`)
                        .join(' · ')}
                    </div>
                  )}
                  <div className="provider__actions">
                    <button
                      type="button"
                      className="button button--small"
                      disabled={state === 'missing' || result === 'running'}
                      onClick={() => void test(name)}
                    >
                      {result === 'running' ? 'Testing…' : 'Test'}
                    </button>
                    {result && result !== 'running' && (
                      <span className="provider__test" data-ok={!result.error}>
                        {result.error
                          ? `Failed: ${result.error.slice(0, 120)}`
                          : `OK in ${(result.latency_ms / 1000).toFixed(1)}s (“${(result.content ?? '').trim().slice(0, 20)}”)`}
                      </span>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
          <p className="providers__hint">
            &ldquo;Key set&rdquo; means a key is there, not that it has allowance left: a daily limit shows
            up only after a call is refused, as &ldquo;Skipped for …&rdquo;. These keys come from{' '}
            <code>HEXMIND_GROQ_API_KEY</code> / <code>HEXMIND_GEMINI_API_KEY</code> in the project{' '}
            <code>.env</code> (restart the backend after changing them); to add any other key, use Models
            &amp; Keys. Keys are never shown in the app.
          </p>
        </div>
      )}
    </section>
  )
}
