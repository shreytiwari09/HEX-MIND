import { fireEvent, render, screen } from '@testing-library/react'
import { FolderOpen } from 'lucide-react'
import { describe, expect, it, vi } from 'vitest'

import { EmptyState } from './EmptyState'

describe('EmptyState', () => {
  it('shows an icon, the title and the description', () => {
    const { container } = render(<EmptyState title="No runs yet">Edit requests in the chat start runs.</EmptyState>)
    expect(screen.getByText('No runs yet')).toBeInTheDocument()
    expect(screen.getByText('Edit requests in the chat start runs.')).toBeInTheDocument()
    expect(container.querySelector('.empty-state__icon svg')).not.toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('leaves the description out when there is none', () => {
    const { container } = render(<EmptyState title="No missions yet" />)
    expect(container.querySelector('.empty-state__body')).toBeNull()
  })

  it('shows an action button that calls back', () => {
    const onClick = vi.fn()
    render(
      <EmptyState title="No workspace open" icon={FolderOpen} action={{ label: 'Open folder', onClick }} />
    )
    fireEvent.click(screen.getByRole('button', { name: 'Open folder' }))
    expect(onClick).toHaveBeenCalledOnce()
  })

  it('can disable the action', () => {
    render(<EmptyState title="No workspace open" action={{ label: 'Open folder', onClick: vi.fn(), disabled: true }} />)
    expect(screen.getByRole('button', { name: 'Open folder' })).toBeDisabled()
  })

  it('compact has no icon tile and keeps the title, description and action', () => {
    const onClick = vi.fn()
    const { container } = render(
      <EmptyState compact title="No missions yet" icon={FolderOpen} action={{ label: 'Go', onClick }}>
        Nothing here.
      </EmptyState>
    )
    expect(container.querySelector('.empty-state--compact')).not.toBeNull()
    expect(container.querySelector('.empty-state__icon')).toBeNull()
    expect(container.querySelector('svg')).toBeNull()
    expect(screen.getByText('No missions yet')).toBeInTheDocument()
    expect(screen.getByText('Nothing here.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Go' }))
    expect(onClick).toHaveBeenCalledOnce()
  })

  it('the full version keeps the icon tile', () => {
    const { container } = render(<EmptyState title="Pick one" />)
    expect(container.querySelector('.empty-state--compact')).toBeNull()
    expect(container.querySelector('.empty-state__icon')).not.toBeNull()
  })

  it('can make the action primary', () => {
    render(<EmptyState title="x" action={{ label: 'New mission', onClick: vi.fn(), primary: true }} />)
    expect(screen.getByRole('button', { name: 'New mission' })).toHaveClass('button--primary')
  })
})
