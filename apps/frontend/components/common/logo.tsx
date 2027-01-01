/** The Pelagis lockup: the app tile and the name in the text colour. */
export function Logo({
  className = '',
  style,
}: {
  className?: string
  style?: React.CSSProperties
}) {
  return (
    <span className={`inline-flex items-center gap-[0.45em] ${className}`} style={style}>
      {/* In em, so the tile keeps its proportion to the name wherever it is set. */}
      {/* eslint-disable-next-line @next/next/no-img-element -- an SVG gains nothing from the image optimiser */}
      <img src="/logo.svg" alt="" width={36} height={36} className="size-[1.5em] shrink-0" />
      <span className="font-semibold tracking-[-0.03em]">Pelagis</span>
    </span>
  )
}
