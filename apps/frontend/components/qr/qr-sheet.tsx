'use client'

import { useEffect, useState } from 'react'
import { Printer } from '@phosphor-icons/react/dist/ssr'
import { Sheet } from '@/components/common/sheet'
import { QrCard } from '@/components/qr/qr-card'
import { getDiscover } from '@/lib/api/commerce'
import { discoverUrl } from '@/lib/qr'
import { SHARED, type Lang } from '@/lib/strings/shared'
import type { KnowledgeCard } from '@/lib/api/fish'
import type { components } from '@/lib/api/schema'

type Lot = components['schemas']['LotResponse']

export function QrSheet({
  open,
  onClose,
  lot,
  card = null,
  lang = 'en',
}: {
  open: boolean
  onClose: () => void
  lot: Lot
  /** The lot's knowledge card when the caller already has it; fetched otherwise. */
  card?: KnowledgeCard | null
  lang?: Lang
}) {
  const T = SHARED[lang].qr
  const url = discoverUrl(lot.public_slug)
  const [copied, setCopied] = useState(false)
  const [loaded, setLoaded] = useState<{ slug: string; card: KnowledgeCard } | null>(null)

  useEffect(() => {
    if (card || !open) return
    let cancelled = false
    getDiscover(lot.public_slug)
      .then((data) => {
        if (!cancelled) setLoaded({ slug: lot.public_slug, card: data.card })
      })
      .catch(() => {
        // A lot without a card still prints: taste and texture read "-".
      })
    return () => {
      cancelled = true
    }
  }, [card, open, lot.public_slug])

  const shown = card ?? (loaded?.slug === lot.public_slug ? loaded.card : null)

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={T.title}
      closeLabel={SHARED[lang].shell.close}
      variant="modal"
      actions={
        <button
          type="button"
          // Hands off to the device: the restaurant picks the printer, the paper
          // and the copies, and a kiosk or a phone share sheet works the same.
          onClick={() => window.print()}
          aria-label={T.print}
          title={T.print}
          className="grid size-11 shrink-0 place-items-center rounded-full text-ink-muted transition-colors hover:bg-bg-sunken hover:text-ink active:scale-[0.98]"
        >
          <Printer className="size-5" aria-hidden />
        </button>
      }
      footer={
        <div className="flex items-center gap-2">
          <input
            readOnly
            aria-label={T.url}
            value={url}
            className="text-body-sm min-h-11 min-w-0 flex-1 rounded-[var(--radius-input)] border border-line-input bg-transparent px-3 text-ink"
          />
          <button
            type="button"
            onClick={async () => {
              await navigator.clipboard.writeText(url)
              setCopied(true)
            }}
            className="text-body-sm min-h-11 shrink-0 rounded-full border border-line-strong px-4 text-ink"
          >
            {copied ? T.copied : T.copy}
          </button>
        </div>
      }
    >
      <QrCard lot={lot} card={shown} lang={lang} />
    </Sheet>
  )
}
