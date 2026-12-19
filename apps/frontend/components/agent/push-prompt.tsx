'use client'

import { useEffect, useState } from 'react'
import { BellRinging } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { enablePush, pushState, syncPush, type PushState } from '@/lib/agent/push'
import { ID } from '@/lib/agent/strings'

const T = ID.push

/**
 * The notification ask (spec section 9): shown on an approved mandate, never
 * on a first visit, and the browser prompt opens only when the buyer presses
 * the button. Renders nothing where push cannot work (no key on the server,
 * an insecure origin, an unsupported browser).
 */
export function PushPrompt({ publicKey }: { publicKey: string | null }) {
  const [state, setState] = useState<PushState | null>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let alive = true
    pushState().then(
      (s) => {
        // This browser may have subscribed under another buyer: claim it for this one.
        if (s === 'enabled') void syncPush().catch(() => undefined)
        if (alive) setState(s)
      },
      () => alive && setState('unsupported')
    )
    return () => {
      alive = false
    }
  }, [])

  if (!publicKey || state === null || state === 'unsupported') return null

  async function enable() {
    setBusy(true)
    setFailed(false)
    try {
      setState(await enablePush(publicKey as string))
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  if (state === 'enabled') return <p className="text-body-sm text-ink-muted">{T.enabled}</p>
  if (state === 'denied') return <p className="text-body-sm text-ink-muted">{T.denied}</p>

  return (
    <div className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:flex-row sm:items-center">
      <BellRinging size={24} weight="duotone" className="shrink-0 text-ink-muted" aria-hidden />
      <p className="text-body-sm flex-1 text-ink">{T.prompt}</p>
      <Button variant="secondary" size="sm" onClick={enable} loading={busy}>
        {T.enable}
      </Button>
      <div aria-live="polite">{failed && <p className="text-body-sm text-state-error">{T.failed}</p>}</div>
    </div>
  )
}
