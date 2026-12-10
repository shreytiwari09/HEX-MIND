import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { topbarClassName } from './topbar'

describe('topbarClassName', () => {
  it('leaves room for the traffic lights on macOS only', () => {
    expect(topbarClassName(true)).toBe('topbar topbar--mac')
    expect(topbarClassName(false)).toBe('topbar')
  })

  it('applies as the class of the header', () => {
    const { container } = render(<header className={topbarClassName(true)} />)
    expect(container.querySelector('header.topbar--mac')).not.toBeNull()
  })
})
