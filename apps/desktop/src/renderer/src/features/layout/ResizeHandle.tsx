import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

interface Props {
  /** Which panel edge this sits on: `vertical` is a line between side-by-side panels (drag left and right). */
  orientation: 'vertical' | 'horizontal'
  /** +1 when dragging towards the right or down makes the panel bigger (sidebar), -1 when it makes it smaller (chat panel, bottom panel). */
  direction: 1 | -1
  label: string
  value: number
  min: number
  max: number
  onChange: (value: number) => void
  onReset: () => void
  /** The grid area of the panel this handle belongs to. */
  area: 'sidebar' | 'right' | 'bottom'
}

const STEP = 16
const BIG_STEP = 64

/** A thin drag handle on the border between two panels, like the sashes in VS Code. The hit area
 * is 6px wide and sits over the border; the accent line shows on hover (after a short delay),
 * while dragging and on keyboard focus. Arrow keys move it 16px (Shift 64px), Home and End jump
 * to the smallest and largest size, double-click puts the panel back to its default size. */
export function ResizeHandle({ orientation, direction, label, value, min, max, onChange, onReset, area }: Props) {
  const [dragging, setDragging] = useState(false)
  const start = useRef<{ pointer: number; value: number } | null>(null)
  const horizontal = orientation === 'horizontal'
  const axis = (event: { clientX: number; clientY: number }) => (horizontal ? event.clientY : event.clientX)

  const stopDragging = () => {
    start.current = null
    setDragging(false)
    document.body.style.cursor = ''
    document.body.style.userSelect = ''
    document.body.classList.remove('is-resizing')
  }

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    try {
      event.currentTarget.setPointerCapture?.(event.pointerId)
    } catch {
      // Not an active pointer (a synthetic event); dragging still works without capture.
    }
    start.current = { pointer: axis(event), value }
    setDragging(true)
    document.body.style.cursor = horizontal ? 'row-resize' : 'col-resize'
    document.body.style.userSelect = 'none'
    // Frames and the code editor would otherwise swallow the pointer and stall the drag.
    document.body.classList.add('is-resizing')
  }

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return
    const moved = (axis(event) - start.current.pointer) * direction
    onChange(Math.min(max, Math.max(min, start.current.value + moved)))
  }

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? BIG_STEP : STEP
    // The arrow names the way the border moves; `direction` turns that into growing or shrinking.
    const towards = horizontal
      ? { ArrowUp: -1, ArrowDown: 1 }[event.key as 'ArrowUp' | 'ArrowDown']
      : { ArrowLeft: -1, ArrowRight: 1 }[event.key as 'ArrowLeft' | 'ArrowRight']
    if (towards !== undefined) {
      event.preventDefault()
      onChange(Math.min(max, Math.max(min, value + towards * direction * step)))
    } else if (event.key === 'Home') {
      event.preventDefault()
      onChange(min)
    } else if (event.key === 'End') {
      event.preventDefault()
      onChange(max)
    }
  }

  return (
    <div
      className="resize-handle"
      data-area={area}
      data-orientation={orientation}
      data-dragging={dragging}
      role="separator"
      aria-orientation={orientation}
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={stopDragging}
      onPointerCancel={stopDragging}
      onLostPointerCapture={stopDragging}
      onDoubleClick={onReset}
      onKeyDown={onKeyDown}
    />
  )
}
