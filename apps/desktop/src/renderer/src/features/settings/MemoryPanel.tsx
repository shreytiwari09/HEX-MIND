import { useCallback, useEffect, useState } from 'react'

import type { ApiClient } from '../../lib/api'
import { describeError } from '../missions/actions'

type Kind = 'decision' | 'lesson' | 'note'

interface Entry {
  id: string
  kind: Kind
  text: string
  source_mission_id: string | null
  source_mission_title: string | null
  created_at: string
  updated_at: string
}

const KINDS: Kind[] = ['note', 'decision', 'lesson']
const MAX_CHARS = 300 // the same limit as the backend (app/db/models.py MEMORY_TEXT_MAX)

interface Props {
  api: ApiClient
  projectId: string
  projectName: string
}

/** H.E.X's own short notes on a project (PRD D91): decisions from your answers to the PM, lessons
 * from features that failed and then passed, and notes you write. They live in the app's
 * database, never in your project's files. Every agent of the project sees the newest ones. */
export function MemoryPanel({ api, projectId, projectName }: Props) {
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState('')
  const [draftKind, setDraftKind] = useState<Kind>('note')
  const [editing, setEditing] = useState<string | null>(null)
  const [editText, setEditText] = useState('')
  const [editKind, setEditKind] = useState<Kind>('note')

  const load = useCallback(async () => {
    try {
      const loaded = await api.get<Entry[]>(`/projects/${projectId}/memory`)
      if (!Array.isArray(loaded)) throw new Error('unexpected answer')
      setEntries(loaded)
      setError(null)
    } catch (err) {
      setError(describeError(err).message)
    }
  }, [api, projectId])

  useEffect(() => {
    void load()
  }, [load])

  const attempt = async (work: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await work()
      await load()
    } catch (err) {
      setError(describeError(err).message)
    } finally {
      setBusy(false)
    }
  }

  const add = () =>
    attempt(async () => {
      await api.post(`/projects/${projectId}/memory`, { text: draft.trim(), kind: draftKind })
      setDraft('')
    })

  const startEdit = (entry: Entry) => {
    setEditing(entry.id)
    setEditText(entry.text)
    setEditKind(entry.kind)
  }

  const saveEdit = (entry: Entry) =>
    attempt(async () => {
      await api.patch(`/projects/${projectId}/memory/${entry.id}`, { text: editText.trim(), kind: editKind })
      setEditing(null)
    })

  const remove = (entry: Entry) => {
    if (!window.confirm('Delete this memory entry? Agents will no longer see it.')) return
    return attempt(async () => {
      await api.delete(`/projects/${projectId}/memory/${entry.id}`)
      if (editing === entry.id) setEditing(null)
    })
  }

  return (
    <section className="persona-editor" aria-label="Project memory">
      <h2 className="mission__title">Memory for {projectName}</h2>
      <p className="mission__muted">
        What H.E.X remembers about this project: your answers to the PM, and lessons from features that failed and
        then passed. It is kept in the app, not in your project&apos;s files, and you can edit or delete any of it.
        Agents see the newest entries, up to about 2,500 characters in all.
      </p>
      {error && (
        <p role="alert" className="mission__error">
          {error}
        </p>
      )}
      {entries !== null && entries.length === 0 && <p className="mission__muted">Nothing is remembered yet.</p>}
      {entries !== null && entries.length > 0 && (
        <ul className="memory__list" aria-label="Memory entries">
          {entries.map((entry) => (
            <li key={entry.id} className="memory__entry">
              {editing === entry.id ? (
                <div className="memory__edit">
                  <select
                    aria-label="Kind"
                    value={editKind}
                    onChange={(event) => setEditKind(event.target.value as Kind)}
                  >
                    {KINDS.map((kind) => (
                      <option key={kind} value={kind}>
                        {kind}
                      </option>
                    ))}
                  </select>
                  <textarea
                    aria-label="Memory text"
                    value={editText}
                    maxLength={MAX_CHARS}
                    rows={3}
                    onChange={(event) => setEditText(event.target.value)}
                  />
                  <span className="mission__muted">
                    {editText.length} / {MAX_CHARS}
                  </span>
                  <div className="new-mission__actions">
                    <button
                      type="button"
                      className="button button--primary button--small"
                      disabled={busy || editText.trim() === ''}
                      onClick={() => void saveEdit(entry)}
                    >
                      Save
                    </button>
                    <button type="button" className="button button--small" onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <span className="badge memory__kind">{entry.kind}</span>
                  <div className="memory__body">
                    <span>{entry.text}</span>
                    {entry.source_mission_id && (
                      <span className="mission__muted">
                        {' '}
                        from the mission &ldquo;{entry.source_mission_title ?? 'deleted mission'}&rdquo;
                      </span>
                    )}
                  </div>
                  <div className="new-mission__actions">
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Edit: ${entry.text}`}
                      disabled={busy}
                      onClick={() => startEdit(entry)}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Delete: ${entry.text}`}
                      disabled={busy}
                      onClick={() => void remove(entry)}
                    >
                      Delete
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="memory__add">
        <label className="new-mission__field">
          <span>Add a note</span>
          <textarea
            value={draft}
            maxLength={MAX_CHARS}
            rows={2}
            placeholder="For example: always use TypeScript strict mode"
            onChange={(event) => setDraft(event.target.value)}
          />
        </label>
        <span className="mission__muted">
          {draft.length} / {MAX_CHARS}
        </span>
        <select aria-label="Kind of new entry" value={draftKind} onChange={(event) => setDraftKind(event.target.value as Kind)}>
          {KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {kind}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="button button--primary"
          disabled={busy || draft.trim() === ''}
          onClick={() => void add()}
        >
          Add
        </button>
      </div>
    </section>
  )
}
