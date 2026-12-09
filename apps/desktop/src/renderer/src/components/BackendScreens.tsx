import { useState } from 'react'

import type { BackendStatus } from '../../../preload/api'
import { BrandMark } from './BrandMark'

/** Shown while the app starts its backend (PRD D92). */
export function StartingScreen(): React.JSX.Element {
  return (
    <div className="gate" role="status" aria-live="polite">
      <BrandMark size={56} />
      <h1 className="gate__title">Starting H.E.X…</h1>
      <p className="gate__text">The first start can take a minute.</p>
    </div>
  )
}

/** Shown when the backend did not start or stopped. Restart tries again with a fresh backend. */
export function FailedScreen({
  status,
  onRestart
}: {
  status: BackendStatus
  onRestart: () => Promise<void> | void
}): React.JSX.Element {
  const [restarting, setRestarting] = useState(false)
  const restart = (): void => {
    setRestarting(true)
    void Promise.resolve(onRestart()).finally(() => setRestarting(false))
  }
  return (
    <div className="gate" role="alert">
      <BrandMark size={56} />
      <h1 className="gate__title">H.E.X could not start</h1>
      <p className="gate__text">{status.reason ?? 'The backend is not running.'}</p>
      {status.logTail.length > 0 && (
        <pre className="gate__log" tabIndex={0} aria-label="Backend log">
          {status.logTail.join('\n')}
        </pre>
      )}
      <button type="button" className="button button--primary" disabled={restarting} onClick={restart}>
        Restart
      </button>
    </div>
  )
}
