import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '@/api/collections'
import type { IngestionStatus } from '@/api/ingestion'

export function useIngestionMonitor(enabled: boolean, onSnapshot: (status: IngestionStatus) => void) {
  const [status, setStatus] = useState<IngestionStatus | null>(null)
  const [error, setError] = useState('')
  const callback = useRef(onSnapshot)
  callback.current = onSnapshot
  const active = useRef(enabled)
  active.current = enabled
  const controller = useRef<AbortController | null>(null)
  const pending = useRef<Promise<void> | null>(null)
  const generation = useRef(0)
  const refresh = useCallback((): Promise<void> => {
    if (!active.current) return Promise.resolve()
    if (pending.current) return pending.current
    const request = new AbortController()
    controller.current = request
    const started = generation.current
    const task = api<IngestionStatus>('/api/ingestion', { signal: request.signal })
      .then((value) => {
        if (started !== generation.current || request.signal.aborted) return
        setStatus(value)
        setError('')
        callback.current(value)
      })
      .catch(() => {
        if (started !== generation.current || request.signal.aborted) return
        // Discard stale job titles and permissions when access cannot be checked.
        setStatus(null)
        setError('De verwerkingsstatus is niet beschikbaar. BRON probeert het automatisch opnieuw.')
      })
      .finally(() => {
        if (pending.current === task) pending.current = null
      })
    pending.current = task
    return task
  }, [])
  useEffect(() => {
    if (!enabled) {
      setStatus(null)
      setError('')
      return
    }
    void refresh()
    const update = () => { void refresh() }
    const timer = window.setInterval(update, 3000)
    window.addEventListener('focus', update)
    return () => {
      generation.current += 1
      controller.current?.abort()
      pending.current = null
      window.clearInterval(timer)
      window.removeEventListener('focus', update)
    }
  }, [enabled, refresh])
  return { status, error, refresh }
}
