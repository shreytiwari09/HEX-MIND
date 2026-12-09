import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, type ApiClient } from '../../lib/api'
import { MemoryPanel } from './MemoryPanel'

const entry = (id: string, text: string, extra: object = {}) => ({
  id,
  kind: 'note',
  text,
  source_mission_id: null,
  source_mission_title: null,
  created_at: '2026-12-09T10:00:00Z',
  updated_at: '2026-12-09T10:00:00Z',
  ...extra
})

/** A tiny in-memory backend for the memory routes, so the panel's reloads show real results. */
function makeApi(initial: ReturnType<typeof entry>[], failWith?: Error) {
  let rows = [...initial]
  let next = 1
  const api = {
    get: vi.fn(async (_path: string) => {
      if (failWith) throw failWith
      return rows
    }),
    post: vi.fn(async (_path: string, body: { text: string; kind: string }) => {
      if (failWith) throw failWith
      rows = [entry(`new${next++}`, body.text, { kind: body.kind }), ...rows]
      return rows[0]
    }),
    patch: vi.fn(async (path: string, body: { text: string; kind: string }) => {
      const id = path.split('/').pop()
      rows = rows.map((r) => (r.id === id ? { ...r, ...body } : r))
      return rows.find((r) => r.id === id)
    }),
    delete: vi.fn(async (path: string) => {
      const id = path.split('/').pop()
      rows = rows.filter((r) => r.id !== id)
    })
  }
  return api as unknown as ApiClient & typeof api
}

const panel = (api: ApiClient) => render(<MemoryPanel api={api} projectId="p1" projectName="Todo app" />)

afterEach(() => vi.restoreAllMocks())

describe('MemoryPanel', () => {
  it('lists the entries with their kind and the mission that wrote them, and says what agents see', async () => {
    const api = makeApi([
      entry('e1', 'Q: Login? → A: none', { kind: 'decision', source_mission_id: 'm1', source_mission_title: 'Todo app' }),
      entry('e2', 'use tabs')
    ])
    panel(api)

    expect(await screen.findByRole('heading', { name: 'Memory for Todo app' })).toBeInTheDocument()
    const items = within(screen.getByRole('list', { name: 'Memory entries' })).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('decision')
    expect(items[0]).toHaveTextContent('Q: Login? → A: none')
    expect(items[0]).toHaveTextContent('from the mission “Todo app”')
    expect(items[1]).toHaveTextContent('use tabs')
    expect(screen.getByText(/about 2,500 characters/)).toBeInTheDocument()
    expect(api.get).toHaveBeenCalledWith('/projects/p1/memory')
  })

  it('says so when nothing is remembered', async () => {
    panel(makeApi([]))

    expect(await screen.findByText('Nothing is remembered yet.')).toBeInTheDocument()
  })

  it('adds a note, shows the character limit, and clears the box', async () => {
    const api = makeApi([])
    panel(api)
    const box = await screen.findByRole('textbox', { name: 'Add a note' })

    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled()
    fireEvent.change(box, { target: { value: '  prefer small functions ' } })
    expect(screen.getByText('25 / 300')).toBeInTheDocument()
    expect(box).toHaveAttribute('maxlength', '300')
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/memory', { text: 'prefer small functions', kind: 'note' })
    )
    expect(await screen.findByText('prefer small functions')).toBeInTheDocument()
    expect(box).toHaveValue('')
  })

  it('edits an entry in place and saves it with PATCH', async () => {
    const api = makeApi([entry('e1', 'use tabs')])
    panel(api)

    fireEvent.click(await screen.findByRole('button', { name: 'Edit: use tabs' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Memory text' }), { target: { value: 'use spaces' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Kind' }), { target: { value: 'decision' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1/memory/e1', { text: 'use spaces', kind: 'decision' })
    )
    expect(await screen.findByText('use spaces')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Memory text' })).toBeNull()
  })

  it('cancels an edit without saving', async () => {
    const api = makeApi([entry('e1', 'use tabs')])
    panel(api)

    fireEvent.click(await screen.findByRole('button', { name: 'Edit: use tabs' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Memory text' }), { target: { value: 'changed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(api.patch).not.toHaveBeenCalled()
    expect(screen.getByText('use tabs')).toBeInTheDocument()
  })

  it('deletes an entry only after you confirm', async () => {
    const api = makeApi([entry('e1', 'use tabs')])
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    panel(api)
    const button = await screen.findByRole('button', { name: 'Delete: use tabs' })

    fireEvent.click(button)
    expect(api.delete).not.toHaveBeenCalled()
    fireEvent.click(button)

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/projects/p1/memory/e1'))
    expect(await screen.findByText('Nothing is remembered yet.')).toBeInTheDocument()
    expect(confirm).toHaveBeenCalledTimes(2)
  })

  it('shows the backend message when something fails', async () => {
    panel(makeApi([], new ApiError(404, 'x', { detail: 'project not found' })))

    expect(await screen.findByRole('alert')).toHaveTextContent('project not found')
  })
})
