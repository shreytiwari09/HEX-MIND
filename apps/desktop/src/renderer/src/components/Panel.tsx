import type { ReactNode } from 'react'

interface PanelHeaderProps {
  title: string
  actions?: ReactNode
}

export function PanelHeader({ title, actions }: PanelHeaderProps) {
  return (
    <div className="panel-header">
      <span className="panel-header__title">{title}</span>
      {actions && <div className="panel-header__actions">{actions}</div>}
    </div>
  )
}
