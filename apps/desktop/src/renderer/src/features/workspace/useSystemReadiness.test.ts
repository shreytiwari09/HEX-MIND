import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ApiClient, SystemReadiness } from '../../lib/api'
import { pollDelay, useSystemReadiness } from './useSystemReadiness'

const ready: SystemReadiness = {
  docker: true,
  docker_installed: true,
  docker_error: null,
  git: true,
  images: { 'node:22-alpine': true, 'python:3.11-slim': true },
  pull: { state: 'idle', image: null, message: null }
}

describe('pollDelay', () => {
  it('is slow when everything is ready', () => {
    expect(pollDelay(ready)).toBe(15000)
  })
  it('is 3 seconds while Docker, Git or an image is missing', () => {
    expect(pollDelay({ ...ready, docker: false })).toBe(3000)
    expect(pollDelay({ ...ready, git: false })).toBe(3000)
    expect(pollDelay({ ...ready, images: { 'node:22-alpine': true, 'python:3.11-slim': false } })).toBe(3000)
  })
  it('is 2 seconds while images download', () => {
    const pulling = { state: 'pulling', image: 'node:22-alpine', message: null } as const
    expect(pollDelay({ ...ready, docker: false, pull: pulling })).toBe(2000)
  })
})

describe('useSystemReadiness polling', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('asks again after 3 seconds while Docker is missing, and after 15 seconds once ready', async () => {
    const get = vi.fn().mockResolvedValueOnce({ ...ready, docker: false }).mockResolvedValue(ready)
    const api = { get, post: vi.fn() } as unknown as ApiClient
    const { result } = renderHook(() => useSystemReadiness(api, true))

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(get).toHaveBeenCalledTimes(1)
    expect(result.current.readiness?.docker).toBe(false)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2999)
    })
    expect(get).toHaveBeenCalledTimes(1)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(get).toHaveBeenCalledTimes(2)
    expect(result.current.readiness?.docker).toBe(true)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14999)
    })
    expect(get).toHaveBeenCalledTimes(2)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(get).toHaveBeenCalledTimes(3)
  })
})

describe('useSystemReadiness startDocker', () => {
  it('posts to the start endpoint and then asks for a new answer', async () => {
    const get = vi.fn().mockResolvedValue({ ...ready, docker: false })
    const post = vi.fn().mockResolvedValue({ started: true })
    const api = { get, post } as unknown as ApiClient
    const { result } = renderHook(() => useSystemReadiness(api, true))
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1))

    act(() => result.current.startDocker())
    expect(post).toHaveBeenCalledWith('/system/docker/start')
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2))
    expect(result.current.dockerStartError).toBeNull()
  })

  it('keeps the message when the backend refuses', async () => {
    const get = vi.fn().mockResolvedValue({ ...ready, docker: false })
    const post = vi.fn().mockRejectedValue(new Error('Docker Desktop is not installed'))
    const api = { get, post } as unknown as ApiClient
    const { result } = renderHook(() => useSystemReadiness(api, true))
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1))

    act(() => result.current.startDocker())
    await waitFor(() => expect(result.current.dockerStartError).toBe('Docker Desktop is not installed'))
  })
})
