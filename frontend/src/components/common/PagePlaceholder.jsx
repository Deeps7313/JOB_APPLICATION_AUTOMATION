import { Link } from 'react-router-dom'

// Shared placeholder used by every Phase 1 page. It states what the page will
// do and which phase implements it, so the scaffold is navigable but does not
// pretend to be functional.
export default function PagePlaceholder({ title, purpose, phase }) {
  return (
    <section className="mx-auto max-w-3xl space-y-4">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        {phase ? (
          <p className="mt-1 inline-block rounded bg-slate-200 px-2 py-0.5 text-xs font-medium uppercase tracking-wide text-slate-700">
            {phase}
          </p>
        ) : null}
      </header>
      <p className="text-slate-700">{purpose}</p>
      <p className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        This route is registered and routed, but the handler is not implemented
        in Phase 1. The corresponding backend endpoint returns HTTP 501 until its
        phase is complete.
      </p>
      <Link to="/" className="inline-block text-sm text-brand-600 underline">
        Back to dashboard
      </Link>
    </section>
  )
}
