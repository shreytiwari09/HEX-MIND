import type { ApiClient } from '../../lib/api'
import { NotificationsPanel } from '../notifications/NotificationsPanel'
import { AppearancePanel } from './AppearancePanel'
import { MemoryPanel } from './MemoryPanel'
import { PrivacyPanel } from './PrivacyPanel'
import { ProvidersPanel } from './ProvidersPanel'
import { SearchKeyPanel } from './SearchKeyPanel'

export type SettingsSection = 'appearance' | 'fallback' | 'privacy' | 'memory' | 'search' | 'notifications'

const SECTIONS: { id: SettingsSection; label: string; needsProject?: boolean }[] = [
  { id: 'appearance', label: 'Appearance' },
  { id: 'fallback', label: 'Fallback models' },
  { id: 'privacy', label: 'Privacy', needsProject: true },
  { id: 'memory', label: 'Memory', needsProject: true },
  { id: 'search', label: 'Web search' },
  { id: 'notifications', label: 'Notifications' }
]

/** The sections that exist now: Privacy and Memory belong to the open project. */
export function settingsSections(hasProject: boolean) {
  return SECTIONS.filter((section) => hasProject || !section.needsProject)
}

interface NavProps {
  hasProject: boolean
  current: SettingsSection
  onSelect: (section: SettingsSection) => void
}

/** The Settings sidebar: one button per section, like the nav of Models & Keys. */
export function SettingsNav({ hasProject, current, onSelect }: NavProps) {
  return (
    <nav className="mission-list" aria-label="Settings sections">
      {settingsSections(hasProject).map((section) => (
        <button
          key={section.id}
          type="button"
          className="mission-list__item"
          aria-current={current === section.id ? 'true' : undefined}
          onClick={() => onSelect(section.id)}
        >
          {section.label}
        </button>
      ))}
    </nav>
  )
}

interface ScreenProps {
  api: ApiClient
  section: SettingsSection
  project: { id: string; name: string } | null
  onOpenModels: () => void
  onNotificationsChange: (on: boolean) => void
}

/** The Settings canvas: the chosen section only. A section that needs a project falls back to
 * Appearance when none is open. */
export function SettingsScreen({ api, section, project, onOpenModels, onNotificationsChange }: ScreenProps) {
  const shown = settingsSections(project !== null).some((s) => s.id === section) ? section : 'appearance'
  return (
    <div className="settings">
      {shown === 'appearance' && <AppearancePanel />}
      {shown === 'fallback' && <ProvidersPanel api={api} onOpenModels={onOpenModels} />}
      {shown === 'privacy' && project && <PrivacyPanel key={project.id} api={api} projectId={project.id} projectName={project.name} />}
      {shown === 'memory' && project && <MemoryPanel key={`memory-${project.id}`} api={api} projectId={project.id} projectName={project.name} />}
      {shown === 'search' && <SearchKeyPanel api={api} />}
      {shown === 'notifications' && <NotificationsPanel onChange={onNotificationsChange} />}
    </div>
  )
}
