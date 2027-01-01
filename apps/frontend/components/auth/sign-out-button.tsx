'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { SignOut } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { disablePush } from '@/lib/agent/push'
import { logout } from '@/lib/api/auth'
import { SHARED, type Lang } from '@/lib/strings/shared'

/**
 * Signs out and lands on the sign-in screen.
 *
 * The session cookie is httponly, so only the API can clear it: if that call
 * fails the person is still signed in, and saying nothing would leave them
 * believing a shared phone is safe to hand over.
 */
export function SignOutButton({
  block = false,
  lang = 'en',
}: {
  block?: boolean
  lang?: Lang
}) {
  const router = useRouter()
  const T = SHARED[lang].shell
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function signOut() {
    setBusy(true)
    setError('')
    try {
      // Before the session ends: removing the subscription needs it.
      await disablePush().catch(() => undefined)
      await logout()
      router.replace('/account')
      // Every server-rendered page read the old session; drop them.
      router.refresh()
    } catch {
      setError(T.signOutFailed)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <Button
        type="button"
        variant="secondary"
        block={block}
        loading={busy}
        icon={<SignOut size={16} aria-hidden />}
        onClick={() => void signOut()}
      >
        {T.signOut}
      </Button>
      {error && (
        <p className="text-body-sm text-state-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
