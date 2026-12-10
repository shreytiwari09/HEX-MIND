/** The H.E.X Mind mark ("Code hive"): a hexagon drawn only by its two sides, which read as
 * < and > (code), around a solid hexagon (the shared mind). One colour: it takes the text
 * colour, so it works in the dark and light themes. Source: design/logo/mark.svg. */
export function BrandMark({ size = 22 }: { size?: number }): React.JSX.Element {
  return (
    <svg
      className="brand-mark"
      width={size}
      height={size}
      viewBox="0 0 100 100"
      aria-hidden="true"
      focusable="false"
    >
      <g fill="none" stroke="currentColor" strokeWidth="11" strokeLinecap="round" strokeLinejoin="round">
        <polyline points="31,15 10,50 31,85" />
        <polyline points="69,15 90,50 69,85" />
      </g>
      <polygon points="64,50 57,62.12 43,62.12 36,50 43,37.88 57,37.88" fill="currentColor" />
    </svg>
  )
}
