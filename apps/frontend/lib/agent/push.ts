'use client'

import { deletePushSubscription, savePushSubscription } from '@/lib/api/agent'

export type PushState = 'unsupported' | 'default' | 'denied' | 'enabled'

export function pushSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    window.isSecureContext &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  )
}

/** The VAPID public key (base64url) as the bytes PushManager.subscribe wants. */
function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
  return bytes
}

async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null
  const registration = await navigator.serviceWorker.getRegistration('/')
  return (await registration?.pushManager.getSubscription()) ?? null
}

/**
 * On sign-out, while the session still exists: the server forgets this
 * device, then the browser drops the subscription. Otherwise, on a shared
 * phone, the next buyer would see the previous buyer's notifications and a
 * prompt claiming theirs are already on. The browser side runs even if the
 * server call fails.
 */
export async function disablePush(): Promise<void> {
  const subscription = await currentSubscription()
  if (!subscription) return
  try {
    await deletePushSubscription(subscription.endpoint)
  } catch {
    // Offline: the server row stays until the push service reports it gone.
  }
  await subscription.unsubscribe()
}

/**
 * A subscription this browser already has is re-saved for the buyer signed in
 * now. The server keys subscriptions by endpoint, so this moves it to them if
 * someone else had it. True when there was one to save.
 */
export async function syncPush(): Promise<boolean> {
  const subscription = await currentSubscription()
  if (!subscription) return false
  await savePushSubscription(subscription.toJSON())
  return true
}

/** Where this browser stands, without asking anything. */
export async function pushState(): Promise<PushState> {
  if (!pushSupported()) return 'unsupported'
  if (Notification.permission === 'denied') return 'denied'
  if (Notification.permission === 'default') return 'default'
  const registration = await navigator.serviceWorker.getRegistration('/')
  const subscription = await registration?.pushManager.getSubscription()
  return subscription ? 'enabled' : 'default'
}

/**
 * Ask for permission, register the worker, subscribe, and tell the server.
 * Call only from a click: browsers refuse a permission prompt nobody asked for,
 * and the spec asks for it after a mandate is approved, not on first visit.
 */
export async function enablePush(publicKey: string): Promise<PushState> {
  if (!pushSupported()) return 'unsupported'
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') return permission === 'denied' ? 'denied' : 'default'
  const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' })
  await navigator.serviceWorker.ready
  const subscription =
    (await registration.pushManager.getSubscription()) ??
    (await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) }))
  await savePushSubscription(subscription.toJSON())
  return 'enabled'
}
