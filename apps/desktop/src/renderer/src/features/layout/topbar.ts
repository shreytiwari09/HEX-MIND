/** The top bar is the window's title bar. On macOS the window frame is hidden (hiddenInset), so
 * the traffic lights sit inside the bar and the logo moves right of them (see .topbar--mac). */
export function topbarClassName(mac: boolean): string {
  return mac ? 'topbar topbar--mac' : 'topbar'
}
