import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { CircleNotch } from '@phosphor-icons/react/dist/ssr'

type Variant = 'primary' | 'outline' | 'secondary' | 'ghost' | 'danger'
type Size = 'sm' | 'md' | 'lg'

const VARIANT: Record<Variant, string> = {
  primary: 'primary-fill hover:brightness-110',
  secondary:
    'border border-line-strong text-ink hover:bg-bg-sunken hover:border-ink-faint',
  outline: 'border border-accent-bright text-accent-bright hover:bg-accent/10',
  ghost: 'text-ink hover:bg-bg-sunken',
  danger:
    'border border-state-error text-state-error hover:border-danger hover:bg-danger hover:text-white',
}

const SIZE: Record<Size, string> = {
  sm: 'min-h-11 px-4 text-body-sm',
  md: 'h-11 px-5 text-body-sm',
  lg: 'h-13 px-6 text-body',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  loading?: boolean
  /** Read out while loading; pass it on pages that are not in English. */
  loadingLabel?: string
  /** Stretches to the container. Default for primary actions on phones. */
  block?: boolean
  icon?: ReactNode
}

export function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  loadingLabel = 'Loading',
  block = false,
  icon,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={[
        'relative inline-flex shrink-0 items-center justify-center gap-2 rounded-full',
        'font-medium whitespace-nowrap',
        'transition-[transform,background-color,border-color,color,filter]',
        'duration-150 ease-[var(--ease-out-quint)]',
        'active:translate-y-px active:scale-[0.98]',
        'disabled:pointer-events-none disabled:opacity-45',
        VARIANT[variant],
        SIZE[size],
        block ? 'w-full' : '',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {/* The label stays in flow while loading, just invisible, so the button
          keeps its exact width and nothing around it reflows. */}
      <span
        className={[
          'inline-flex items-center gap-2',
          loading ? 'invisible' : '',
        ].join(' ')}
      >
        {icon}
        {children}
      </span>
      {loading && (
        <span className="absolute inset-0 grid place-items-center">
          <CircleNotch className="size-4 animate-spin" aria-hidden />
          <span className="sr-only">{loadingLabel}</span>
        </span>
      )}
    </button>
  )
}
