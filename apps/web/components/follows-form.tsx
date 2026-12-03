"use client";

import Link from "next/link";
import { useState, useTransition } from "react";
import { setFollow } from "@/app/follow-actions";
import { attempt } from "@/lib/attempt";
import { MAX_FOLLOWS, QUERY_MAX, type Follow } from "@/lib/follows";
import { useReady } from "@/lib/use-ready";

// "People, places and things" in Preferences: any words to follow, and the stories followed.
export function FollowsForm({ follows }: { follows: Follow[] }) {
  const ready = useReady();
  const [words, setWords] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, startTransition] = useTransition();
  const run = (target: { query: string } | { storyId: number }, follow: boolean, done: string) =>
    startTransition(async () => {
      setMessage(null);
      const result = await attempt(() => setFollow(target, follow));
      setMessage(result.ok ? { ok: true, text: done } : { ok: false, text: result.message });
      if (result.ok && follow) setWords("");
    });
  return (
    <section
      id="follows"
      aria-labelledby="follows-title"
      data-ready={ready}
      className="scroll-mt-8 border-t border-rule pt-6 pb-8"
    >
      <h2 id="follows-title" className="text-xl">
        People, places and things
      </h2>
      <p className="meta mt-1">
        Follow any words you could search for: a country, a person, a company, a team. Each gets its
        newest stories on your front page.
      </p>
      <form
        className="mt-4"
        onSubmit={(e) => {
          e.preventDefault();
          run({ query: words }, true, `Following ${words.trim()}.`);
        }}
      >
        <label htmlFor="follow-words" className="font-semibold">
          Follow
        </label>
        <div className="mt-1 flex max-w-xl flex-wrap gap-3">
          <input
            id="follow-words"
            className="field min-w-0 flex-1"
            placeholder="Cyprus, Arsenal, Nvidia…"
            aria-describedby="follow-help"
            autoComplete="off"
            maxLength={QUERY_MAX}
            value={words}
            onChange={(e) => setWords(e.target.value)}
          />
          <button
            type="submit"
            className="button button-secondary"
            disabled={pending || words.trim().length < 2 || follows.length >= MAX_FOLLOWS}
          >
            {pending ? "Saving…" : "Follow"}
          </button>
        </div>
        <p id="follow-help" className="meta mt-1">
          One at a time, up to {MAX_FOLLOWS}. Put words in quotes to match them together.
        </p>
      </form>
      {follows.length ? (
        <ul
          aria-label="What you follow"
          className="mt-5 divide-y divide-rule border-y border-rule xl:grid xl:grid-cols-2 xl:gap-x-10"
        >
          {follows.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-4 py-1">
              <span className="min-w-0 break-words">
                {f.query ?? (
                  <>
                    <span className="meta">Story · </span>
                    <Link href={`/story/${f.story_id}`}>{f.title ?? "A story"}</Link>
                  </>
                )}
              </span>
              <button
                type="button"
                className="min-h-11 shrink-0 cursor-pointer text-sm text-ink-muted underline hover:text-ink"
                disabled={pending}
                aria-label={`Stop following ${f.query ?? f.title ?? "this story"}`}
                onClick={() =>
                  run(
                    f.query ? { query: f.query } : { storyId: f.story_id! },
                    false,
                    "No longer followed.",
                  )
                }
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {message ? (
        <p
          role={message.ok ? "status" : "alert"}
          className={
            message.ok
              ? "mt-4 text-sm text-ink-muted"
              : "mt-4 border-l-2 border-accent pl-4 text-sm"
          }
        >
          {message.text}
        </p>
      ) : null}
    </section>
  );
}
