import Link from 'next/link'
import { Fish } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { EmptyState } from '@/components/common/empty-state'
import { getMeAsServer } from '@/lib/api/server'
import { SHARED, type Lang } from '@/lib/strings/shared'

export default async function NotFound() {
  let lang: Lang = 'id'
  try {
    if ((await getMeAsServer()).role === 'operator') lang = 'en'
  } catch {
    // Signed out, or the API is down: a visitor reads Indonesian.
  }
  const T = SHARED[lang].notFound

  return (
    <div lang={lang} className="flex flex-col items-center py-10">
      <h1 className="text-h1 text-center text-ink">{T.title}</h1>
      <EmptyState
        icon={Fish}
        message={T.body}
        action={
          <Link href={lang === 'en' ? '/operator/lots' : '/marketplace'}>
            <Button type="button">{T.action}</Button>
          </Link>
        }
      />
    </div>
  )
}
