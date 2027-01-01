/*
 * Pelagis service worker: web push for the buyer agent (spec section 9).
 *
 * The server sends {title, body, url, tag} (apps/main_api/agent/push.py).
 * Tapping the notification opens `url`, the approval queue or a mandate, in
 * an open Pelagis tab when there is one. Only same-origin paths are followed,
 * so a push can never send the buyer to another site.
 */

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  event.waitUntil(
    self.registration.showNotification(data.title || 'Pelagis', {
      body: data.body || '',
      tag: data.tag || 'pelagis',
      renotify: Boolean(data.tag),
      icon: '/icon-192.png',
      lang: 'id',
      data: { url: data.url || '/agent/approvals' },
    })
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/agent/approvals', self.location.origin)
  if (target.origin !== self.location.origin) return
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => new URL(w.url).origin === target.origin)
      if (open) return open.focus().then((w) => w.navigate(target.href))
      return self.clients.openWindow(target.href)
    })
  )
})
