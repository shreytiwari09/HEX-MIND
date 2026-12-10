import { Moon, Sun } from 'lucide-react'

import { useTheme } from '../features/settings/useTheme'

/** The top bar button that flips between the dark and light theme. The icon shows the theme you
 * would switch to. The choice is saved, so it replaces "match system". */
export function ThemeToggle() {
  const { resolved, toggle } = useTheme()
  const label = resolved === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'
  return (
    <button type="button" className="icon-button" aria-label={label} title={label} onClick={toggle}>
      {resolved === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  )
}
