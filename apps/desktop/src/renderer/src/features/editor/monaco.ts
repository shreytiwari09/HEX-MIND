import { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'
import CssWorker from 'monaco-editor/language/css/css.worker?worker'
import HtmlWorker from 'monaco-editor/language/html/html.worker?worker'
import JsonWorker from 'monaco-editor/language/json/json.worker?worker'
import TsWorker from 'monaco-editor/language/typescript/ts.worker?worker'

// Bundle Monaco locally (the default loader fetches it from a CDN, which the CSP forbids).
self.MonacoEnvironment = {
  getWorker(_workerId: string, label: string) {
    switch (label) {
      case 'json':
        return new JsonWorker()
      case 'css':
      case 'scss':
      case 'less':
        return new CssWorker()
      case 'html':
      case 'handlebars':
      case 'razor':
        return new HtmlWorker()
      case 'typescript':
      case 'javascript':
        return new TsWorker()
      default:
        return new EditorWorker()
    }
  }
}

loader.config({ monaco })

export const HEX_THEME = 'hex-dark'
export const HEX_LIGHT_THEME = 'hex-light'

/** The editor theme that goes with the app theme (colours match the tokens in styles/tokens.css). */
export function monacoThemeFor(theme: 'dark' | 'light'): string {
  return theme === 'dark' ? HEX_THEME : HEX_LIGHT_THEME
}

/** The editor's font: the same mono stack as the rest of the app, 13px. */
export const EDITOR_FONT_FAMILY = "'Geist Mono Variable', ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
export const EDITOR_FONT_SIZE = 13

monaco.editor.defineTheme(HEX_THEME, {
  base: 'vs-dark',
  inherit: true,
  rules: [],
  colors: {
    'editor.background': '#000000',
    'editorGutter.background': '#000000',
    'editor.foreground': '#ededed',
    'editor.lineHighlightBackground': '#0f0f0f',
    'editor.selectionBackground': '#4c9bff4d',
    'editor.inactiveSelectionBackground': '#4c9bff26',
    'editorCursor.foreground': '#4c9bff',
    'editorLineNumber.foreground': '#5c5c5c',
    'editorLineNumber.activeForeground': '#a1a1a1',
    'editorIndentGuide.background1': '#1f1f1f',
    'editorWidget.background': '#141414',
    'editorWidget.border': '#333333',
    'editorSuggestWidget.background': '#141414',
    'editorSuggestWidget.border': '#333333',
    'diffEditor.insertedTextBackground': '#45c07a22',
    'diffEditor.removedTextBackground': '#f25c5f22',
    'scrollbarSlider.background': '#2a2a2a99',
    'scrollbarSlider.hoverBackground': '#3d3d3dcc'
  }
})

monaco.editor.defineTheme(HEX_LIGHT_THEME, {
  base: 'vs',
  inherit: true,
  rules: [],
  colors: {
    'editor.background': '#ffffff',
    'editorGutter.background': '#ffffff',
    'editor.foreground': '#0a0a0a',
    'editor.lineHighlightBackground': '#f7f7f7',
    'editor.selectionBackground': '#0062e033',
    'editor.inactiveSelectionBackground': '#0062e01a',
    'editorCursor.foreground': '#0062e0',
    'editorLineNumber.foreground': '#a3a3a3',
    'editorLineNumber.activeForeground': '#5c5c5c',
    'editorIndentGuide.background1': '#ececec',
    'editorWidget.background': '#fafafa',
    'editorWidget.border': '#d1d1d1',
    'editorSuggestWidget.background': '#fafafa',
    'editorSuggestWidget.border': '#d1d1d1',
    'diffEditor.insertedTextBackground': '#16833f1f',
    'diffEditor.removedTextBackground': '#d1242f1a',
    'scrollbarSlider.background': '#d4d4d499',
    'scrollbarSlider.hoverBackground': '#b5b5b5cc'
  }
})

// Monaco measures characters once; do it again when the web font has loaded so the cursor and
// selections line up with the text.
void document.fonts?.load(`${EDITOR_FONT_SIZE}px 'Geist Mono Variable'`).then(() => monaco.editor.remeasureFonts())

/** Model URI for a workspace file; scoped by project so two projects never share a model. */
export function modelPath(projectId: string, path: string): string {
  return `file:///${projectId}/${path}`
}

export function disposeModel(projectId: string, path: string): void {
  monaco.editor.getModel(monaco.Uri.parse(modelPath(projectId, path)))?.dispose()
}

export { monaco }
