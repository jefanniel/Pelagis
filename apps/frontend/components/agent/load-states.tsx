import { WarningCircle } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { Skeleton } from '@/components/common/skeleton'
import { ID } from '@/lib/agent/strings'

/** A load that failed with nothing to show: what failed, why, and a way to try again. */
export function LoadFailed({ title, reason, onRetry }: { title: string; reason: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-5">
      <p className="text-body flex items-center gap-2 font-medium text-ink">
        <WarningCircle size={20} weight="fill" className="shrink-0 text-state-error" aria-hidden />
        {title}
      </p>
      <p className="text-body-sm text-ink-muted">{reason}</p>
      <Button variant="secondary" size="sm" onClick={onRetry}>
        {ID.common.retry}
      </Button>
    </div>
  )
}

function CardSkeleton() {
  return (
    <div className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-line bg-surface p-4">
      <div className="flex items-center gap-3">
        <Skeleton className="size-11 shrink-0" />
        <div className="flex flex-1 flex-col gap-2">
          <Skeleton className="h-5 w-3/5" />
          <Skeleton className="h-4 w-4/5" />
        </div>
      </div>
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-11 w-full rounded-full" />
    </div>
  )
}

/** Card-shaped placeholders while a list loads, so the page does not jump when it arrives. */
export function CardsLoading({ count = 2, className = 'flex flex-col gap-3' }: { count?: number; className?: string }) {
  return (
    <div role="status" className={className} aria-busy="true" aria-label={ID.common.loading}>
      {Array.from({ length: count }, (_, i) => (
        <CardSkeleton key={i} />
      ))}
    </div>
  )
}

export function MandateCardsLoading() {
  return <CardsLoading count={3} className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3" />
}
