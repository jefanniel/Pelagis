import { rm } from 'node:fs/promises'
import { connect } from 'node:net'
import path from 'node:path'
import { expect, test } from '@playwright/test'

/*
 * A visitor who leaves while a photo size is being made for the first time must
 * not block that size for the visitors after them.
 *
 * Next.js before 16.4.0 read the original photo over the first visitor's
 * connection. When that closed mid-read, the size stayed pending and every later
 * request for it hung until the server restarted. The bug depends on the moment
 * of the cut, so this cuts 48 first requests off at different moments;
 * on 16.3.2 most of them blocked their size.
 *
 * Needs `next start` from this folder: only a size that is not cached yet goes
 * through the code in question, so the image cache is emptied first.
 */

const PHOTOS = ['tenggiri.jpeg', 'tuna.jpeg', 'sea.jpg', 'mujair.jpg', 'gelama.jpg', 'nila.jpg']
const WIDTHS = [640, 750, 828, 1080, 1200, 1600, 1920, 2048]
const ACCEPT = 'image/webp'

// The window is the first few milliseconds, while the original is read.
const CASES = PHOTOS.flatMap((photo) => WIDTHS.map((width) => `/_next/image?url=%2F${photo}&w=${width}&q=75`)).map(
  (url, i) => ({ url, cutAfterMs: i % 8 })
)

/** Sends the request, then drops the connection without reading the answer. */
function cutOff(base: URL, url: string, afterMs: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const socket = connect(Number(base.port || 80), base.hostname, () => {
      socket.write(`GET ${url} HTTP/1.1\r\nHost: ${base.host}\r\nAccept: ${ACCEPT}\r\n\r\n`, () => {
        const sent = performance.now()
        // Not setTimeout: on Windows it is only good to about 15 ms.
        const wait = () => {
          if (performance.now() - sent < afterMs) return setImmediate(wait)
          socket.destroy()
          resolve()
        }
        wait()
      })
    })
    socket.on('error', reject)
  })
}

test('a cut-off request never blocks a photo size for the next visitor', async ({ request, baseURL }) => {
  await rm(path.resolve('.next/cache/images'), { recursive: true, force: true })
  const base = new URL(baseURL!)

  const next: Promise<string>[] = []
  for (const { url, cutAfterMs } of CASES) {
    await cutOff(base, url, cutAfterMs)
    await new Promise((resolve) => setTimeout(resolve, 100))
    next.push(
      request
        .get(url, { headers: { accept: ACCEPT }, timeout: 20_000 })
        .then((r) => `${r.status()} ${r.headers()['content-type']}`, () => 'no answer')
        .then((answer) => (answer === '200 image/webp' ? '' : `${url} cut after ${cutAfterMs} ms: ${answer}`))
    )
  }
  expect((await Promise.all(next)).filter(Boolean)).toEqual([])
})
