import { join } from 'node:path'

import { app, BrowserWindow, dialog, ipcMain, net, protocol, shell, type IpcMainInvokeEvent } from 'electron'

import { IPC, type AppInfo } from '../preload/api'
import { APP_ORIGIN, APP_SCHEME, fileUrl, resolveAppFile } from './appProtocol'
import { BackendManager } from './backend'
import { openableInBrowser } from './links'

/** Set by electron-vite while running `electron-vite dev`. */
const devServerUrl = process.env['ELECTRON_RENDERER_URL']

// The installed app and a development run keep their data (database, worktrees, logs) apart.
// Without this both would use the package name, `@hexmind/desktop`. Set before anything reads
// `userData` and before the single-instance lock, which is per user-data folder.
const APP_DIR_NAME = app.isPackaged ? 'H.E.X Mind' : 'H.E.X Mind (dev)'
app.setPath('userData', join(app.getPath('appData'), APP_DIR_NAME))

function startBackend(): BackendManager {
  return new BackendManager({
    isPackaged: app.isPackaged,
    platform: process.platform,
    appPath: app.getAppPath(),
    resourcesPath: process.resourcesPath,
    userDataDir: app.getPath('userData'),
    devServerUrl
  })
}

function isAppUrl(url: string): boolean {
  if (devServerUrl) return url.startsWith(devServerUrl)
  return url.startsWith(`${APP_ORIGIN}/`)
}

/** Only our own renderer may call privileged IPC handlers. */
function assertTrustedSender(event: IpcMainInvokeEvent): void {
  const url = event.senderFrame?.url ?? ''
  if (!isAppUrl(url)) throw new Error(`Rejected IPC from untrusted frame: ${url}`)
}

function registerIpc(backend: BackendManager): void {
  ipcMain.handle(IPC.getBackend, (event) => {
    assertTrustedSender(event)
    return backend.config
  })
  ipcMain.handle(IPC.backendStatus, (event) => {
    assertTrustedSender(event)
    return backend.status
  })
  ipcMain.handle(IPC.restartBackend, (event) => {
    assertTrustedSender(event)
    // Progress comes back as status pushes; the call itself returns at once.
    void backend.restart()
  })
  ipcMain.handle(IPC.appInfo, (event): AppInfo => {
    assertTrustedSender(event)
    return { version: app.getVersion(), platform: process.platform }
  })
  // Main only picks the folder; the backend validates it and owns all file access.
  ipcMain.handle(IPC.pickWorkspace, async (event): Promise<string | null> => {
    assertTrustedSender(event)
    const owner = BrowserWindow.fromWebContents(event.sender)
    const options = {
      title: 'Open or create a project folder',
      buttonLabel: 'Open',
      // createDirectory: the New Folder button on macOS; promptToCreate: typing a new name on Windows
      properties: ['openDirectory' as const, 'createDirectory' as const, 'promptToCreate' as const]
    }
    const result = owner
      ? await dialog.showOpenDialog(owner, options)
      : await dialog.showOpenDialog(options)
    return result.canceled ? null : (result.filePaths[0] ?? null)
  })
}

function createWindow(backend: BackendManager): void {
  const win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 960,
    minHeight: 600,
    show: false,
    title: 'H.E.X Mind',
    backgroundColor: '#000000',
    autoHideMenuBar: true,
    // macOS: the top bar of the app is the title bar; the traffic lights sit inside it (centred in
    // its 40px). Windows and Linux keep the native frame.
    ...(process.platform === 'darwin'
      ? { titleBarStyle: 'hiddenInset' as const, trafficLightPosition: { x: 14, y: 13 } }
      : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })

  win.once('ready-to-show', () => win.show())
  const unsubscribe = backend.onStatus((status) => {
    if (!win.isDestroyed()) win.webContents.send(IPC.backendStatusChanged, status)
  })
  win.once('closed', unsubscribe)

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (openableInBrowser(url)) void shell.openExternal(url)
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (event, url) => {
    if (isAppUrl(url)) return
    event.preventDefault() // the app window never leaves the app
    if (openableInBrowser(url)) void shell.openExternal(url)
  })

  if (devServerUrl) {
    void win.loadURL(devServerUrl)
  } else {
    void win.loadURL(`${APP_ORIGIN}/index.html`)
  }
}

// Must run before the app is ready. "standard" gives app:// pages a real origin.
protocol.registerSchemesAsPrivileged([
  { scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } }
])

function serveRenderer(): void {
  const root = join(__dirname, '../renderer')
  protocol.handle(APP_SCHEME, (request) => {
    const file = resolveAppFile(root, request.url)
    if (!file) return new Response('Not found', { status: 404 })
    return net.fetch(fileUrl(file))
  })
}

// One app at a time: a second launch would start a second backend on the same data.
if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  let backend: BackendManager | null = null

  app.on('second-instance', () => {
    const win = BrowserWindow.getAllWindows()[0]
    if (!win) return
    if (win.isMinimized()) win.restore()
    win.focus()
  })

  app.whenReady().then(() => {
    if (!devServerUrl) serveRenderer()
    const manager = startBackend()
    backend = manager
    registerIpc(manager)
    createWindow(manager)
    void manager.start() // the window shows "Starting H.E.X…" until the backend answers
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow(manager)
    })
  })

  // Hold the quit until the backend and its children are gone (at most 10 s).
  let stopped = false
  app.on('before-quit', (event) => {
    if (stopped || !backend) return
    event.preventDefault()
    stopped = true
    const manager = backend
    void Promise.race([manager.stop(), new Promise((resolve) => setTimeout(resolve, 10_000))]).finally(() => {
      manager.killNow()
      app.quit()
    })
  })
  // If the app dies some other way, do not leave the backend behind.
  process.on('exit', () => backend?.killNow())
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP'] as const) process.on(signal, () => app.quit())

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') app.quit()
  })
}
