import { Inbox, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

interface EmptyStateProps {
  title: string
  /** One short line under the title. */
  children?: ReactNode
  icon?: LucideIcon
  action?: { label: string; onClick: () => void; disabled?: boolean; primary?: boolean }
  /** Text only, no icon tile: for sidebars, the bottom panel and the chat panel. The full version
   * (with the icon) is for the main canvas. */
  compact?: boolean
}

/** What a panel or view shows when it has nothing to show: what is missing, why or what to do, and
 * at most one button. The full version is centred with an icon; `compact` is text only. */
export function EmptyState({ title, children, icon: Icon = Inbox, action, compact = false }: EmptyStateProps) {
  return (
    <div className={compact ? 'empty-state empty-state--compact' : 'empty-state'}>
      {!compact && (
        <span className="empty-state__icon" aria-hidden="true">
          <Icon size={20} strokeWidth={1.75} />
        </span>
      )}
      <p className="empty-state__title">{title}</p>
      {children && <div className="empty-state__body">{children}</div>}
      {action && (
        <button
          type="button"
          className={action.primary ? 'button button--primary empty-state__action' : 'button empty-state__action'}
          disabled={action.disabled}
          onClick={action.onClick}
        >
          {action.label}
        </button>
      )}
    </div>
  )
}
