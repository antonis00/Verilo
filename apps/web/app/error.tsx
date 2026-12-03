"use client";

import Link from "next/link";

// Something went wrong on a page: shown inside Verilo's own frame, with a way on.
export default function PageError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="mx-auto max-w-prose py-10">
      <p className="kicker">Something went wrong</p>
      <h1 className="mt-2 text-2xl md:text-3xl">This page didn’t load</h1>
      <p className="mt-3 text-ink-muted">
        Your connection may have dropped, or something broke on our side.
      </p>
      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" className="button" onClick={reset}>
          Try again
        </button>
        <Link href="/" className="button button-secondary">
          Go to the front page
        </Link>
      </div>
    </div>
  );
}
