import Link from "next/link";
import { StoryMark } from "@/components/visit";
import type { Block } from "@/lib/follows";
import { ago } from "@/lib/sources";

// "What you follow": a short list of headlines for each thing the reader follows, so a small
// subject always has its place whatever the day's big news is.
export function FollowBlocks({
  blocks,
  quiet,
  now,
}: {
  blocks: Block[];
  quiet: string[];
  now: number;
}) {
  if (!blocks.length && !quiet.length) return null;
  return (
    <section aria-labelledby="follow-title" className="border-b border-rule py-8">
      <div className="flex flex-wrap items-center justify-between gap-x-6">
        <h2 id="follow-title" className="kicker">
          What you follow
        </h2>
        <Link href="/preferences#follows" className="meta inline-flex min-h-11 items-center">
          Follow more
        </Link>
      </div>
      {blocks.length ? (
        <div className="grid gap-x-10 gap-y-7 md:grid-cols-2 lg:grid-cols-3">
          {blocks.map((b) => (
            <section key={b.key} aria-labelledby={`follow-${b.key}`}>
              <h3 id={`follow-${b.key}`} className="border-b border-ink pb-1 text-lg">
                <Link href={b.href} className="quiet-link">
                  {b.label}
                </Link>
              </h3>
              {b.note ? <p className="meta mt-2">{b.note}</p> : null}
              <ul>
                {b.stories.map((s) => (
                  <li key={s.id} className="border-b border-rule py-2.5 last:border-b-0">
                    <Link href={`/story/${s.id}`} className="quiet-link font-serif leading-snug">
                      {s.headline}
                    </Link>
                    <p className="meta mt-0.5">
                      {s.outlets} {s.outlets === 1 ? "outlet" : "outlets"} ·{" "}
                      <time dateTime={s.updated}>{ago(s.updated, now)}</time>
                      <StoryMark id={s.id} />
                    </p>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      ) : null}
      {quiet.length ? (
        <p className="meta mt-5">Nothing in the last four days about {quiet.join(", ")}.</p>
      ) : null}
    </section>
  );
}
