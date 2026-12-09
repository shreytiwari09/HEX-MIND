import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'

import { IPC, type BackendStatus, type HexApi } from './api'

const api: HexApi = {
  getBackend: () => ipcRenderer.invoke(IPC.getBackend),
  appInfo: () => ipcRenderer.invoke(IPC.appInfo),
  pickWorkspace: () => ipcRenderer.invoke(IPC.pickWorkspace),
  onBackendStatus: (callback) => {
    let pushed = false // a push that arrives first is newer than the answer to the first read
    const listener = (_event: IpcRendererEvent, status: BackendStatus): void => {
      pushed = true
      callback(status)
    }
    ipcRenderer.on(IPC.backendStatusChanged, listener)
    void ipcRenderer.invoke(IPC.backendStatus).then((status: BackendStatus) => {
      if (!pushed) callback(status)
    })
    return () => {
      ipcRenderer.removeListener(IPC.backendStatusChanged, listener)
    }
  },
  restartBackend: () => ipcRenderer.invoke(IPC.restartBackend)
}

contextBridge.exposeInMainWorld('hex', api)
