import { notFound } from 'next/navigation'

// The app has two root layouts and no shared one, so Next has nowhere to show
// our not-found page for an address that matches no route. This catches those.
export default function MissingPage() {
  notFound()
}
