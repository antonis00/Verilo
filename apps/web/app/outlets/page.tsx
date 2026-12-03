import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ratedOutlets, type RatedOutlet } from "@/lib/news";
import { COUNTRY_LABEL, LEAN_LABEL, TIER_LABEL, type Tier } from "@/lib/sources";

export const metadata: Metadata = {
  title: "Outlets and ratings",
  description: "Every outlet Verilo reads, how reliable we rate it, where it leans, and why.",
};

// Every outlet with its ratings and the reason for them, so a reader can check the labels.
export default function OutletsPage() {
  return (
    <div className="mx-auto max-w-prose py-6 md:py-10">
      <p className="kicker">Standards</p>
      <h1 className="mt-2 text-2xl md:text-3xl">Outlets and ratings</h1>
      <p className="mt-4 text-ink-muted">
        Verilo rates every outlet itself: how reliable it is and where it leans. The ratings are our
        judgement, not facts about the outlet. What each label means is on{" "}
        <Link href="/about#ratings">How it works</Link>.
      </p>
      <p className="mt-3 text-ink-muted">
        The first ratings were set in November 2026 from what is generally known of public
        media-bias ratings. They were not checked one by one against those sites. An outlet says
        “Reviewed” with a date once its rating has been.
      </p>
      <Suspense fallback={<p className="meta mt-6">Loading…</p>}>
        <List />
      </Suspense>
    </div>
  );
}

async function List() {
  const outlets = await ratedOutlets();
  const date = (iso: string) =>
    new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" }).format(
      new Date(iso),
    );
  const row = (o: RatedOutlet) => (
    <li key={o.id} className="border-t border-rule py-4">
      <h3 className="text-lg leading-snug">
        <a href={o.homepage} rel="noopener noreferrer" className="quiet-link">
          {o.name}
        </a>
      </h3>
      <p className="meta mt-1">
        {COUNTRY_LABEL[o.country] ?? o.country} · {LEAN_LABEL[o.lean]} ·{" "}
        {o.reviewed_on ? `Reviewed ${date(o.reviewed_on)}` : "Not yet reviewed"}
      </p>
      <p className="mt-1 text-sm text-ink-muted">{o.rating_basis}</p>
    </li>
  );
  return (
    <>
      {([1, 2, 3] as Tier[]).map((tier) => {
        const group = outlets.filter((o) => o.tier === tier);
        return group.length ? (
          <section key={tier} aria-labelledby={`tier-${tier}`} className="mt-10">
            <h2 id={`tier-${tier}`} className="text-xl">
              {TIER_LABEL[tier]} ({group.length})
            </h2>
            <ul className="mt-4">{group.map(row)}</ul>
          </section>
        ) : null;
      })}
    </>
  );
}
