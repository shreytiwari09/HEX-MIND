---
name: H.E.X Mind
description: A desktop IDE where a team of AI agent personas builds software; quiet monochrome chrome around code and agent work.
colors:
  dark-canvas: "#000000"
  dark-panel: "#0a0a0a"
  dark-raised: "#141414"
  dark-active: "#1f1f1f"
  dark-hairline: "#222222"
  dark-hairline-strong: "#333333"
  dark-text: "#ededed"
  dark-text-muted: "#a1a1a1"
  dark-text-faint: "#808080"
  dark-accent: "#4c9bff"
  dark-accent-hover: "#6cadff"
  dark-primary-bg: "#ededed"
  dark-primary-fg: "#0a0a0a"
  dark-primary-hover: "#ffffff"
  dark-success: "#45c07a"
  dark-warning: "#f0b43c"
  dark-danger: "#f25c5f"
  light-canvas: "#ffffff"
  light-panel: "#fafafa"
  light-raised: "#f2f2f2"
  light-active: "#e8e8e8"
  light-hairline: "#e6e6e6"
  light-hairline-strong: "#d1d1d1"
  light-text: "#0a0a0a"
  light-text-muted: "#5c5c5c"
  light-text-faint: "#6e6e6e"
  light-accent: "#0062e0"
  light-accent-hover: "#0052bd"
  light-primary-bg: "#0a0a0a"
  light-primary-fg: "#ffffff"
  light-primary-hover: "#262626"
  light-success: "#16833f"
  light-warning: "#9a5b00"
  light-danger: "#d1242f"
typography:
  display:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 600
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: "28px"
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  body-sm:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  label:
    fontFamily: "Geist Variable, -apple-system, Segoe UI, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 400
  mono:
    fontFamily: "Geist Mono Variable, ui-monospace, SF Mono, Menlo, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 400
    fontFeature: "tnum"
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  pill: "999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
  page-x: "40px"
components:
  button-primary:
    backgroundColor: "{colors.dark-primary-bg}"
    textColor: "{colors.dark-primary-fg}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "30px"
  button-primary-hover:
    backgroundColor: "{colors.dark-primary-hover}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.dark-text}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "30px"
  button-secondary-hover:
    backgroundColor: "{colors.dark-active}"
  button-danger:
    backgroundColor: "transparent"
    textColor: "{colors.dark-danger}"
    rounded: "{rounded.md}"
    height: "30px"
  button-small:
    padding: "0 8px"
    height: "24px"
    typography: "{typography.body-sm}"
  icon-button:
    backgroundColor: "transparent"
    textColor: "{colors.dark-text-faint}"
    rounded: "{rounded.md}"
    size: "28px"
  input:
    backgroundColor: "{colors.dark-raised}"
    textColor: "{colors.dark-text}"
    rounded: "{rounded.md}"
    padding: "0 8px"
    height: "32px"
  segmented:
    backgroundColor: "{colors.dark-raised}"
    rounded: "{rounded.md}"
    padding: "2px"
  segmented-item-active:
    backgroundColor: "{colors.dark-active}"
    textColor: "{colors.dark-text}"
    rounded: "{rounded.sm}"
    height: "22px"
  tab:
    textColor: "{colors.dark-text-muted}"
    typography: "{typography.body-sm}"
    padding: "0 8px"
    height: "32px"
  list-item:
    backgroundColor: "transparent"
    textColor: "{colors.dark-text}"
    rounded: "{rounded.md}"
    padding: "4px 8px"
  list-item-hover:
    backgroundColor: "{colors.dark-raised}"
  list-item-current:
    backgroundColor: "{colors.dark-active}"
  card:
    backgroundColor: "{colors.dark-panel}"
    rounded: "{rounded.lg}"
    padding: "12px"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.dark-text-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "1px 8px"
  palette:
    backgroundColor: "{colors.dark-panel}"
    rounded: "{rounded.lg}"
    width: "620px"
---

# Design System: H.E.X Mind

## Overview

**Creative North Star: "The Quiet Instrument"**

H.E.X Mind plays the pro-IDE category straight, at the craft level of VS Code, Cursor, Zed, Linear and Warp. The code and the agents' work are the content; the chrome recedes into near-monochrome greys on a true black (or pure white) canvas. Hierarchy comes from tone steps and hairlines, never from colour. One blue exists, and it only marks where you are: focus, selection, the caret, links and the resize line.

Density is desktop-tight: 13px UI text, 26–34px rows, 4px grid. Headings are sentence case with slightly negative tracking. The rejected direction is the blue-grey "AI dashboard" with indigo accents and uppercase tracked labels.

Dark is the default; light is a full peer, not an afterthought. Every component style reads tokens from `styles/tokens.css`, never raw colours, so both themes stay in lockstep. The theme is set as `data-theme` on `<html>` before first paint; the choice is Dark, Light or Match system (default Dark), flipped instantly from the top bar.

**Key Characteristics:**
- True black #000 / white #fff canvas; panels one step off (#0a0a0a / #fafafa); 1px hairlines.
- Geist for the UI at 13px, Geist Mono for code, paths, numbers, and model names.
- Primary actions are inverted monochrome, never blue.
- Flat: shadows exist only on floating overlays.
- VS Code-style shell with drag-resizable panels that remember their size.

## Colors

Near-monochrome greys do all the structural work; one restrained blue marks attention; three semantic hues report state.

### Primary
- **Signal Blue** (dark-accent / light-accent): focus rings (2px `--focus-ring`), focused input borders, text selection (30% / 20% alpha), the caret (inputs and Monaco), links, checkbox and radio fill, and the 2px resize line. Hover shifts to accent-hover. A 14% / 10% `accent-soft` tint exists for selected-state washes.

### Neutral
- **Void** (dark-canvas) / **Paper** (light-canvas): the editor canvas and page backgrounds.
- **Panel** (dark-panel / light-panel): top bar, activity bar, sidebar, chat panel, bottom panel, status bar, cards, overlays.
- **Raised** (dark-raised / light-raised): hover rows, chat message bodies, inline code, segmented track, dark input fill.
- **Active** (dark-active / light-active): selected list rows, pressed segments, user messages, button hover.
- **Hairline** and **Hairline Strong**: panel dividers and card borders; strong for control outlines, overlay edges and keycaps.
- **Ink / Muted / Faint** text: primary text, secondary text, and hints, placeholders, idle icons.
- **Inverted Primary** (primary-bg / primary-fg / primary-hover): primary button and the enabled send button. Dark theme: near-white on black; light theme: near-black on white.

### Semantic
- **Success / Warning / Danger** (both themes in frontmatter), each with a soft tint (`success-soft` 14%/10%, `warning-soft` 12%/10%, `danger-soft` 12%/8%) for banners, done-step markers and the danger-button hover. They colour text, dots, 1px borders and tints; never panel fills at full strength.
- `--info` equals the accent hex in each theme and colours running/review task states and info toasts.

### Named Rules
**The One Blue Rule.** Blue marks only focus, selection, caret, links and resize lines. Primary buttons, active tabs, the active activity-bar indicator and selected rows use ink and grey steps, not blue.

**The Token-Only Rule.** Component CSS references `var(--…)` tokens; raw hex lives only in `tokens.css` and the matching Monaco themes in `features/editor/monaco.ts`.

## Typography

**UI Font:** Geist Variable (with -apple-system, Segoe UI, system-ui)
**Mono Font:** Geist Mono Variable (with ui-monospace, SF Mono, Menlo, Consolas)

Both are bundled (`@fontsource-variable/geist`, `/geist-mono`); nothing is fetched at runtime.

**Character:** A neutral, engineered grotesk paired with its own mono, so code, data and chrome read as one family.

### Hierarchy
- **Display** (600, 24px, -0.02em): Welcome title and the backend starting/failed screens.
- **Headline** (600, 20px/28px, -0.02em): page titles on Models & Keys, Agents, new mission, Experiments.
- **Title** (600, 16px, -0.01em): mission titles, Settings panel titles (24px line), summary values.
- **Body** (400, 13px; 1.5 for prose): everything by default, tree rows, editor tabs. Intros max 72ch, empty-state bodies 36ch.
- **Body small** (12px): tabs, panel headers (500), field labels (500), banners, secondary notes.
- **Label** (11px): status bar, chips, keycaps, message meta, paths in recents.
- **Mono** (Geist Mono, 13px in Monaco; 11–12px in chips, statuses and file lists): code, paths, model names, durations. Numbers in tables, metrics, costs and the status bar use tabular figures.

Section headings are 13px/600. The command palette input is 15px.

### Named Rules
**The Sentence Case Rule.** Headings, labels, group titles and buttons are sentence case. Tracking is 0 or negative (-0.01em to -0.02em on headings); nothing is uppercase or positively tracked.

## Layout

**The shell grid** (`.app`): columns `48px activity | sidebar | minmax(0,1fr) canvas | right chat panel`; rows `40px top bar | 1fr | bottom panel | 24px status bar`. The top bar and status bar span all columns; the activity bar and sidebar span the canvas and bottom rows; the right panel spans both too. Hidden panels collapse their track to 0 but keep their stored size.

- **Top bar** (40px): the window drag region. On macOS the traffic lights sit inside it (`hiddenInset`), so content starts at 78px; Windows keeps its native frame. Every clickable child opts out of dragging.
- **Activity bar** (48px): 48×40 icon items; Settings pinned to the bottom by a flexible spacer.
- **Resizable panels:** sidebar default 260px (180–520), chat panel 380px (280–720), bottom panel 220px (120 to 70% of window height), closed by default. The canvas never goes below 320px; the sidebar yields before the chat panel when space runs out. Sizes persist in localStorage (`hex.layout`) as requested, and are fitted to the window when shown.
- **Pages:** 32px top padding, 40px side padding, 16px gap. Form pages max 760px; dashboards and tables max 1120px. Settings stacks panels with 32px, a hairline, 32px between them.
- **Welcome:** a 600px column starting at 9vh: the setup checklist ("Set up this computer"), then Get started.
- **Rhythm:** 4px grid (4, 8, 12, 16, 20, 24, 32; 40 for page sides). Rows: tree and diff files 26px, panel headers and tabs 32px, editor tabs 34px, palette items 34px, form fields 32px.

## Elevation & Depth

Flat by default. Depth is tonal: canvas, panel, raised, active, separated by 1px hairlines. Only floating overlays (command palette, toasts) cast a shadow, over a dimming backdrop for the palette (60% black dark, 30% light).

### Shadow Vocabulary
- **Overlay** (`--shadow-overlay`; dark `0 16px 48px rgb(0 0 0 / 60%), 0 2px 8px rgb(0 0 0 / 40%)`, light `0 16px 48px rgb(0 0 0 / 14%), 0 2px 8px rgb(0 0 0 / 8%)`): command palette and toasts only.
- **Focus ring** (`0 0 0 2px var(--accent)`; inset variant in activity bar, trace and provenance rows): keyboard focus only.
- **State ring** (unblurred 1–3px `success-soft` spread): the live status-bar dot and the active topology node.

### Named Rules
**The Flat Panel Rule.** Panels, cards and lists never cast shadows; if something needs separating, step the surface tone or add a hairline.

## Shapes

Small, consistent radii: 4px for keycaps, inline code, segments and status-bar items; 6px for buttons, inputs, list rows and icon buttons; 8px for cards, fieldsets, the composer, code blocks and overlays; full pill for chips, badges, status pills and dots. Shell panels and activity-bar items are square. Borders are always 1px; the only heavier edges are the 2px active indicators (activity bar left bar, editor tab top line, resize line) and the 2px keycap bottom.

**The Logo.** "Code hive": a hexagon drawn only by its two sides, reading as < and >, around a solid hexagon. Strokes 11 units with round caps and joins on a 100-unit box. One colour, `currentColor` in the app (`BrandMark`: 22px in the top bar, 56px on Welcome and the backend screens). Sources in `design/logo`: `mark.svg` (#0a0a0a), `mark-white.svg`, and lockups where "H.E.X" is ink and "Mind" is grey (#9a9a9a on dark, #6b6b6b on light). The macOS app icon places the mark (#f2f2f2) on a dark rounded tile with a subtle vertical shade; that tile treatment belongs to the OS icon only, not to the interface.

## Components

### Buttons
Restrained and solid; 30px high, 12px sides, 6px radius, weight 500, label-width (never stretched to a column).
- **Primary:** inverted monochrome (primary-bg / primary-fg), no border; hover goes one step brighter (dark) or lighter (light).
- **Secondary:** transparent with a hairline-strong border; hover fills with the active grey.
- **Danger:** danger border and text; hover fills with danger-soft.
- **Small:** 24px, 8px sides, 12px text. **Icon button:** 28px square (18px small), faint icon, raised hover, ink when pressed.
- **Disabled:** 40% opacity, not-allowed cursor. **Focus:** the 2px blue ring.

### Inputs / Fields
- **Style:** 1px hairline-strong border, 6px radius, `input-bg` fill (raised grey in dark, white in light), 32px in forms, placeholder in faint text, blue caret.
- **Focus:** border turns blue plus the 2px focus ring.
- **Composer:** one 8px-radius box holding the textarea (min 88px) and the send button in its corner; the box takes the focus treatment.
- **Labels:** 12px/500 muted, 6px above the control. Fieldsets: 1px hairline, 8px radius.

### Segmented control
A raised-grey track (2px padding, 6px radius) of 22px segments (4px radius, 12px/500 muted). The checked segment takes `segment-active-bg` (active grey in dark, white in light) and ink text.

### Tabs
- **View tabs:** 32px, 12px muted text, a 1px ink underline on the selected tab over a hairline baseline.
- **Editor tabs:** 34px, hairline-separated, panel tone; the active tab takes the canvas tone and a 1px ink top line; a 7px dot marks unsaved.

### Lists
Sidebar lists (missions, skills, Settings sections, Models & Keys nav) and the explorer tree: transparent rows, raised on hover, active grey when current; no left-border indicators. Tree rows are 26px, square; list rows are min 26px with 6px radius.

### Cards / Containers
- **Corner Style:** 8px. **Background:** panel tone. **Border:** 1px hairline; active agent cards step to hairline-strong and raised. **Shadow:** none. **Padding:** 12px.

### Chips and pills
Mono 11px chips, pill-shaped, hairline border, muted text (warning variant tints border and text). Status pills: 24px, raised fill, an 8px tone dot.

### Empty states
One component (`EmptyState`), at most one button.
- **Full** (main canvas): centred; a 40px raised tile with a 1px hairline and 8px radius holding a 20px Lucide icon (stroke 1.75) in faint grey; a 13px/500 title; a 12px muted body (max 36ch); the action 12px below.
- **Compact** (sidebars, bottom panel, chat panel): text only, no tile; in sidebars and lists it sits top-left under the list's own button.

### Overlays
- **Command palette:** 620px wide (max 480px tall), 14vh from the top, panel tone, hairline-strong border, 8px radius, overlay shadow over the backdrop; 48px search row at 15px; 34px rows with the active grey for the selected row; a footer of keycap hints. Enters with a 6px rise and 0.985 scale.
- **Toasts:** bottom right above the status bar, 380px, same surface treatment; the icon carries the semantic colour.
- **Keycaps:** 18px, hairline-strong border with a 2px bottom, 4px radius, raised fill, 11px muted.

### Resize handles (signature)
A 6px hit strip centred on the panel border (`role="separator"`, focusable). A 2px blue line appears on hover after a 150ms delay (so passing the border does not flash), and immediately while dragging or on keyboard focus. Double-click resets to the default size; arrow keys move 16px (Shift 64px), Home/End jump to the limits. During a drag, iframes and Monaco stop taking the pointer.

### Navigation
- **Activity bar:** faint icons, muted on hover, ink when current with a 2px ink bar on the left (8px inset); inset blue ring on focus.
- **Status bar:** 24px, panel tone, 11px muted tabular text; items 20px high with 4px radius and active-grey hover; a 7px connection dot in semantic colour.

### Monaco editor
`hex-dark` / `hex-light` themes mirror the tokens: canvas background, ink foreground, blue caret and selection, raised/hairline-strong widgets, semantic diff tints. Geist Mono at 13px, remeasured once the font loads.

### Motion
Fast and quiet: 120ms for hover colour changes, 200ms for overlay entry, easing `cubic-bezier(0.16, 1, 0.3, 1)`. Both durations drop to 0 under reduced motion.

## Do's and Don'ts

### Do:
- **Do** reference tokens for every colour, size and radius, and keep dark and light values paired in `tokens.css` (and `monaco.ts` for the editor).
- **Do** separate surfaces with tone steps (canvas, panel, raised, active) and 1px hairlines.
- **Do** make primary actions inverted monochrome and keep at most one primary per view.
- **Do** use Geist Mono with tabular figures for code, paths, model names, numbers and durations.
- **Do** use the shared `EmptyState`: full in the canvas, compact in sidebars and side panels, one action at most.
- **Do** keep form pages within 760px and dashboards within 1120px, with 32px top and 40px side padding.
- **Do** give every interactive element the 2px blue focus ring (inset where the element is flush with a panel edge).

### Don't:
- **Don't** use gradients, glass or backdrop blur, glows or blurred coloured shadows anywhere in the interface.
- **Don't** use uppercase or positively tracked labels or kickers above headings.
- **Don't** use coloured side borders as status or selection markers on cards, rows or messages (the activity bar's 2px ink indicator is the one IDE-native exception).
- **Don't** fill large areas or primary buttons with the accent; blue stays on focus, selection, caret, links and resize lines.
- **Don't** add shadows to panels, cards or lists; shadows belong to floating overlays only.
- **Don't** add indigo or blue-grey tints to the greys; neutrals are pure grey.
