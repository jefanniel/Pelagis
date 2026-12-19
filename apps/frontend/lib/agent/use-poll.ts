'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '@/lib/api/errors'
import { ID } from './strings'

export interface Polled<T> {
  data: T | null
  /** Set only when there is nothing to show; a failed refresh keeps the last data on screen. */
  error: string | null
  loading: boolean
  reload: () => Promise<void>
}

/** The buyer-facing reason a request failed, in Indonesian. */
export function failureText(cause: unknown): string {
  if (cause instanceof ApiError) {
    if (cause.kind === 'offline' || cause.kind === 'timeout') return ID.common.offline
    if (cause.status === 404) return ID.common.notFound
  }
  return ID.common.serverError
}

/**
 * Fetch now, then every `intervalMs` while the tab is visible. The agent works
 * in the background (new proposals, new runs), so these pages refresh on their
 * own; a hidden tab does not poll, and coming back to it refreshes at once.
 */
export function usePoll<T>(fetcher: () => Promise<T>, intervalMs: number): Polled<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const latest = useRef(fetcher)
  const hasData = useRef(false)

  useEffect(() => {
    latest.current = fetcher
  }, [fetcher])

  const reload = useCallback(async () => {
    try {
      const value = await latest.current()
      hasData.current = true
      setData(value)
      setError(null)
    } catch (cause) {
      if (!hasData.current) setError(failureText(cause))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined
    const start = () => {
      clearInterval(timer)
      timer = setInterval(() => {
        if (document.visibilityState === 'visible') void reload()
      }, intervalMs)
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') void reload()
    }
    void reload()
    start()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [reload, intervalMs])

  return { data, error, loading, reload }
}
