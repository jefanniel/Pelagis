import { Button } from '@/components/common/button'
import { Skeleton } from '@/components/common/skeleton'
import { ID } from '@/lib/agent/strings'

/** A load that failed with nothing to show: what failed, why, and a way to try again. */
export function LoadFailed({ title, reason, onRetry }: { title: string; reason: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-5">
      <p className="text-body text-ink">{title}</p>
      <p className="text-body-sm text-ink-muted">{reason}</p>
      <Button variant="secondary" size="sm" onClick={onRetry}>
        {ID.common.retry}
      </Button>
    </div>
  )
}

/** Card-shaped placeholders while a list loads, so the page does not jump when it arrives. */
export function CardsLoading({ count = 2 }: { count?: number }) {
  return (
    <div className="flex flex-col gap-3" aria-busy="true" aria-label={ID.common.loading}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-5">
          <Skeleton className="h-6 w-4/5" />
          <Skeleton className="h-4 w-3/5" />
          <Skeleton className="h-4 w-2/5" />
          <Skeleton className="mt-2 h-11 w-1/2 rounded-full" />
        </div>
      ))}
    </div>
  )
}
