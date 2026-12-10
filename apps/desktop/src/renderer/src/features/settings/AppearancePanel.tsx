import { useTheme, type ThemePreference } from './useTheme'

const CHOICES: { id: ThemePreference; label: string }[] = [
  { id: 'dark', label: 'Dark' },
  { id: 'light', label: 'Light' },
  { id: 'system', label: 'Match system' }
]

/** Dark, light, or follow the operating system. Saved on this computer. */
export function AppearancePanel() {
  const { preference, setPreference } = useTheme()
  return (
    <section className="persona-editor" aria-label="Appearance">
      <h2 className="mission__title">Appearance</h2>
      <p className="mission__muted">Choose how H.E.X Mind looks. Match system follows your operating system and switches with it.</p>
      <div className="segmented segmented--spaced" role="radiogroup" aria-label="Theme">
        {CHOICES.map((choice) => (
          <button
            key={choice.id}
            type="button"
            role="radio"
            aria-checked={preference === choice.id}
            className="segmented__item"
            onClick={() => setPreference(choice.id)}
          >
            {choice.label}
          </button>
        ))}
      </div>
    </section>
  )
}
