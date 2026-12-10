import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ResizeHandle } from './ResizeHandle'

function setup(props: Partial<Parameters<typeof ResizeHandle>[0]> = {}) {
  const onChange = vi.fn()
  const onReset = vi.fn()
  render(
    <ResizeHandle
      area="sidebar"
      orientation="vertical"
      direction={1}
      label="Resize sidebar"
      value={260}
      min={180}
      max={520}
      onChange={onChange}
      onReset={onReset}
      {...props}
    />
  )
  return { handle: screen.getByRole('separator'), onChange, onReset }
}

describe('ResizeHandle', () => {
  it('is a focusable separator with its value and range', () => {
    const { handle } = setup()
    expect(handle).toHaveAttribute('aria-orientation', 'vertical')
    expect(handle).toHaveAttribute('aria-valuenow', '260')
    expect(handle).toHaveAttribute('aria-valuemin', '180')
    expect(handle).toHaveAttribute('aria-valuemax', '520')
    expect(handle).toHaveAttribute('tabindex', '0')
  })

  it('arrow keys move 16px, Shift moves 64px', () => {
    const { handle, onChange } = setup()
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(276)
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenLastCalledWith(244)
    fireEvent.keyDown(handle, { key: 'ArrowRight', shiftKey: true })
    expect(onChange).toHaveBeenLastCalledWith(324)
  })

  it('arrows name the way the border moves, so a right-hand panel shrinks on ArrowRight', () => {
    const { handle, onChange } = setup({ area: 'right', direction: -1, label: 'Resize chat panel', value: 380, min: 280, max: 720 })
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(364)
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenLastCalledWith(396)
  })

  it('a horizontal handle uses ArrowUp and ArrowDown, and ArrowUp grows the bottom panel', () => {
    const { handle, onChange } = setup({ area: 'bottom', orientation: 'horizontal', direction: -1, label: 'Resize bottom panel', value: 220, min: 120, max: 500 })
    expect(handle).toHaveAttribute('aria-orientation', 'horizontal')
    fireEvent.keyDown(handle, { key: 'ArrowUp' })
    expect(onChange).toHaveBeenLastCalledWith(236)
    fireEvent.keyDown(handle, { key: 'ArrowDown' })
    expect(onChange).toHaveBeenLastCalledWith(204)
    onChange.mockClear()
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(onChange).not.toHaveBeenCalled()
  })

  it('never goes past the limits', () => {
    const { handle, onChange } = setup({ value: 515 })
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(520)
    fireEvent.keyDown(handle, { key: 'ArrowRight', shiftKey: true })
    expect(onChange).toHaveBeenLastCalledWith(520)
  })

  it('Home and End jump to the smallest and largest size', () => {
    const { handle, onChange } = setup()
    fireEvent.keyDown(handle, { key: 'Home' })
    expect(onChange).toHaveBeenLastCalledWith(180)
    fireEvent.keyDown(handle, { key: 'End' })
    expect(onChange).toHaveBeenLastCalledWith(520)
  })

  it('double-click resets', () => {
    const { handle, onReset } = setup()
    fireEvent.doubleClick(handle)
    expect(onReset).toHaveBeenCalledTimes(1)
  })

  it('dragging follows the pointer, clamps, and restores the page afterwards', () => {
    const { handle, onChange } = setup()
    fireEvent.pointerDown(handle, { button: 0, clientX: 300, pointerId: 1 })
    expect(handle).toHaveAttribute('data-dragging', 'true')
    expect(document.body.style.cursor).toBe('col-resize')
    expect(document.body.style.userSelect).toBe('none')

    fireEvent.pointerMove(handle, { clientX: 340, pointerId: 1 })
    expect(onChange).toHaveBeenLastCalledWith(300)
    fireEvent.pointerMove(handle, { clientX: 9000, pointerId: 1 })
    expect(onChange).toHaveBeenLastCalledWith(520)
    fireEvent.pointerMove(handle, { clientX: -9000, pointerId: 1 })
    expect(onChange).toHaveBeenLastCalledWith(180)

    fireEvent.pointerUp(handle, { clientX: 340, pointerId: 1 })
    expect(handle).toHaveAttribute('data-dragging', 'false')
    expect(document.body.style.cursor).toBe('')
    expect(document.body.style.userSelect).toBe('')
  })

  it('does nothing on pointer moves when not dragging', () => {
    const { handle, onChange } = setup()
    fireEvent.pointerMove(handle, { clientX: 500, pointerId: 1 })
    expect(onChange).not.toHaveBeenCalled()
  })

  it('dragging a right-hand panel left makes it bigger', () => {
    const { handle, onChange } = setup({ area: 'right', direction: -1, value: 380, min: 280, max: 720 })
    fireEvent.pointerDown(handle, { button: 0, clientX: 1000, pointerId: 1 })
    fireEvent.pointerMove(handle, { clientX: 940, pointerId: 1 })
    expect(onChange).toHaveBeenLastCalledWith(440)
    fireEvent.pointerUp(handle, { pointerId: 1 })
  })
})
