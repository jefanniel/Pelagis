import Link from 'next/link'
import { Fish } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { EmptyState } from '@/components/common/empty-state'
import { getMeAsServer } from '@/lib/api/server'
import { SHARED } from '@/lib/strings/shared'

export default async function NotFound() {
  let operator = false
  try {
    operator = (await getMeAsServer()).role === 'operator'
  } catch {
    // Signed out, or the API is down: the page for a visitor.
  }
  const T = SHARED.id.notFound

  return (
    <div lang="id" className="flex flex-col items-center py-10">
      <h1 className="text-h1 text-center text-ink">{T.title}</h1>
      <EmptyState
        icon={Fish}
        message={operator ? T.operatorBody : T.body}
        action={
          <Link href={operator ? '/operator/lots' : '/marketplace'}>
            <Button type="button">{operator ? T.operatorAction : T.action}</Button>
          </Link>
        }
      />
    </div>
  )
}
