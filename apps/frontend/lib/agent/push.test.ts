// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ savePushSubscription: vi.fn(), deletePushSubscription: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)

import { disablePush, syncPush } from './push'

const ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc'
let subscription: { endpoint: string; unsubscribe: ReturnType<typeof vi.fn>; toJSON: () => object } | null

beforeEach(() => {
  subscription = {
    endpoint: ENDPOINT,
    unsubscribe: vi.fn().mockResolvedValue(true),
    toJSON: () => ({ endpoint: ENDPOINT, keys: { p256dh: 'p', auth: 'a' } }),
  }
  Object.defineProperty(window, 'isSecureContext', { value: true, configurable: true })
  Object.defineProperty(window, 'PushManager', { value: function PushManager() {}, configurable: true })
  Object.defineProperty(window, 'Notification', { value: { permission: 'granted' }, configurable: true })
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: { getRegistration: vi.fn().mockResolvedValue({ pushManager: { getSubscription: async () => subscription } }) },
  })
  api.deletePushSubscription.mockResolvedValue(undefined)
  api.savePushSubscription.mockResolvedValue(undefined)
})
afterEach(() => vi.clearAllMocks())

describe('push on a shared device (finding 14)', () => {
  it('signing out forgets this device on the server, then unsubscribes the browser', async () => {
    const order: string[] = []
    api.deletePushSubscription.mockImplementation(async () => void order.push('server'))
    subscription!.unsubscribe.mockImplementation(async () => (order.push('browser'), true))
    await disablePush()
    expect(api.deletePushSubscription).toHaveBeenCalledWith(ENDPOINT)
    expect(order).toEqual(['server', 'browser'])
  })

  it('still unsubscribes the browser when the server cannot be reached', async () => {
    api.deletePushSubscription.mockRejectedValue(new Error('offline'))
    await disablePush()
    expect(subscription!.unsubscribe).toHaveBeenCalled()
  })

  it('does nothing without a subscription', async () => {
    subscription = null
    await disablePush()
    expect(api.deletePushSubscription).not.toHaveBeenCalled()
  })

  it('claims an existing subscription for the buyer who is signed in now', async () => {
    expect(await syncPush()).toBe(true)
    expect(api.savePushSubscription).toHaveBeenCalledWith({ endpoint: ENDPOINT, keys: { p256dh: 'p', auth: 'a' } })
  })
})
