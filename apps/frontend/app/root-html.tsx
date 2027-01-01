import localFont from 'next/font/local'
import './globals.css'

// Inter 4.1, display cut, weights 400 to 600. Self-hosted; see fonts/README.md.
const interDisplay = localFont({
  src: './fonts/InterDisplay.woff2',
  variable: '--font-inter-display',
  weight: '400 600',
  display: 'swap',
})

/** Shared html/body for both root layouts. `lang` is the only difference. */
export function RootHtml({ lang, children }: { lang: string; children: React.ReactNode }) {
  return (
    <html
      lang={lang}
      className={`${interDisplay.variable} antialiased`}
      // Scopes the smooth scrolling in globals.css to in-page anchors. Without
      // it Next applies it to route transitions too, which reads as lag.
      data-scroll-behavior="smooth"
    >
      <body className="min-h-dvh">{children}</body>
    </html>
  )
}
