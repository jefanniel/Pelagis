'use client'

import { useEffect, useRef } from 'react'
import Image from 'next/image'
import Link from 'next/link'
import { ArrowLeftIcon } from '@/components/common/icons'
import { ID } from '@/lib/agent/strings'
import type { Mandate } from '@/lib/api/agent'
import { resolveSpecies } from '@/lib/species'

/** Small pieces shared by the agent pages: the design's tags, chips, rules and thumbnails. */

export type Tone = 'blue' | 'green' | 'orange' | 'red' | 'grey'

const TAG: Record<Tone, string> = {
  blue: 'bg-accent/10 text-accent-bright',
  green: 'bg-state-live/10 text-state-live-text',
  orange: 'bg-state-warn/10 text-state-warn',
  red: 'bg-danger/10 text-state-error',
  grey: 'bg-bg-sunken text-ink-muted',
}

export function Tag({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return (
    <span className={`text-label inline-flex shrink-0 items-center rounded-full px-2.5 py-1 leading-none ${TAG[tone]}`}>
      {children}
    </span>
  )
}

const MANDATE_TONE: Record<Mandate['status'], Tone> = {
  draft: 'grey', active: 'blue', paused: 'orange', completed: 'green', expired: 'grey', cancelled: 'red',
}

export function MandateTag({ status }: { status: Mandate['status'] }) {
  return <Tag tone={MANDATE_TONE[status] ?? 'grey'}>{ID.mandates.status[status] ?? status}</Tag>
}

/** A hairline with a small diamond at each end. */
export function Rule({ className = '' }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={[
        'relative h-px shrink-0 bg-line',
        'before:absolute before:-top-[1.5px] before:left-0 before:size-1 before:rotate-45 before:bg-line-strong',
        'after:absolute after:-top-[1.5px] after:right-0 after:size-1 after:rotate-45 after:bg-line-strong',
        className,
      ].join(' ')}
    />
  )
}

/** The catch photo of a species, small. The name is always written beside it. */
export function SpeciesThumb({ speciesId }: { speciesId: string }) {
  return (
    <span className="relative size-11 shrink-0 overflow-hidden rounded-[var(--radius-input)] border border-line-strong bg-bg-sunken">
      <Image src={resolveSpecies(speciesId.replace(/^species_/, '')).photo} alt="" fill sizes="44px" className="object-cover" />
    </span>
  )
}

/** A label over its value. */
export function Fact({ label, children, note }: { label: string; children: React.ReactNode; note?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-label text-ink-muted">{label}</dt>
      <dd className="text-body num mt-0.5 font-medium text-ink">{children}</dd>
      {note && <dd className="text-body-sm num text-ink-muted">{note}</dd>}
    </div>
  )
}

/**
 * Filter chips: one line that scrolls sideways inside itself on a phone, and
 * wraps on a desktop. `active` names the chosen chip, which is kept in view.
 */
export function ChipRow({ label, active, children }: { label: string; active: string; children: React.ReactNode }) {
  const row = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const box = row.current
    const chip = box?.querySelector<HTMLElement>('[aria-pressed="true"], [aria-current="true"]')
    // Moves the row only; scrollIntoView would also move the page.
    if (box && chip) box.scrollLeft += chip.getBoundingClientRect().left - box.getBoundingClientRect().left - 24
  }, [active])
  return (
    <div
      ref={row}
      role="group"
      aria-label={label}
      // The padding leaves room for the focus ring, which overflow would clip.
      className="-mx-1 flex min-w-0 gap-2 overflow-x-auto p-1 [scrollbar-width:none] lg:flex-wrap"
    >
      {children}
    </div>
  )
}

export function chipClass(active: boolean): string {
  return [
    'text-body-sm inline-flex min-h-11 shrink-0 items-center rounded-full border px-4 whitespace-nowrap transition-colors',
    active
      ? 'border-accent-bright bg-accent/10 text-accent-bright'
      : 'border-line-strong text-ink-muted hover:bg-bg-sunken hover:text-ink',
  ].join(' ')
}

/** Equal tabs with a blue line under the open one, and a small diamond at each end of it. */
export function tabClass(active: boolean): string {
  return [
    'text-body-sm relative flex min-h-12 flex-1 items-center justify-center border-b px-3 text-center transition-colors',
    active
      ? [
          'border-accent-bright font-medium text-ink',
          'before:absolute before:-bottom-[3px] before:left-0 before:size-[5px] before:rotate-45 before:bg-accent-bright',
          'after:absolute after:-bottom-[3px] after:right-0 after:size-[5px] after:rotate-45 after:bg-accent-bright',
        ].join(' ')
      : 'border-line-strong text-ink-muted hover:text-ink',
  ].join(' ')
}

/** The heading of an agent sub-page. On a phone the shell shows the title and the arrow instead. */
export function PageHead({ title, back = '/agent', backLabel = ID.nav.back, children }: {
  title: string
  back?: string
  backLabel?: string
  children?: React.ReactNode
}) {
  return (
    <div className="hidden flex-col gap-4 lg:flex">
      <div className="flex min-h-11 items-center gap-2">
        <Link
          href={back}
          aria-label={backLabel}
          className="-ml-2 grid size-11 shrink-0 place-items-center rounded-full text-ink hover:bg-bg-sunken"
        >
          <ArrowLeftIcon size={22} aria-hidden />
        </Link>
        <p className="text-h3 min-w-0 flex-1 truncate text-ink">{title}</p>
        {children}
      </div>
      <Rule />
    </div>
  )
}

/** The blue outline button of the design, for links. */
export const OUTLINE_LINK =
  'text-body-sm inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-full border border-accent-bright px-5 font-medium text-accent-bright hover:bg-accent/10'
