import { Link } from 'react-router-dom'

export default function NotFoundPage() {
  return (
    <div className="mx-auto max-w-lg p-8 text-center">
      <h1 className="text-2xl font-semibold text-slate-900">Page not found</h1>
      <p className="mt-2 text-slate-700">
        That route does not exist. It may have been removed, or the link may be
        incorrect.
      </p>
      <Link to="/" className="mt-4 inline-block text-sm text-brand-600 underline">
        Back to dashboard
      </Link>
    </div>
  )
}
