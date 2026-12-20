import type { Metadata, Viewport } from 'next'
import { LANDING } from '@/lib/marketing/strings'
import { RootHtml } from '../root-html'

export const metadata: Metadata = {
  title: 'Pelagis',
  description: LANDING.description,
}

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
}

export default function MarketingLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return <RootHtml lang="id" htmlClassName="theme-abyss">{children}</RootHtml>
}
