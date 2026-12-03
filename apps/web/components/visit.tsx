"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import {
  changes,
  markRead,
  parseVisits,
  visit,
  whenLabel,
  type Change,
  type StoryNow,
} from "@/lib/visits";

const KEY = "verilo-visits";

// One record per page load, shared by the line at the top and the marks on the cards.
type View = { date: string; last: string | null; list: Change[]; read: Set<number> };
let view: View | null = null;
const listeners = new Set<() => void>();
const publish = (next: View) => {
  view = next;
  listeners.forEach((l) => l());
};
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
const useView = () =>
  useSyncExternalStore(
    subscribe,
    () => view,
    () => null,
  );

const load = () => {
  try {
    return parseVisits(window.localStorage.getItem(KEY));
  } catch {
    return null;
  }
};
const store = (value: unknown) => {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(value));
  } catch {
    // Storage refused (a private window): the page works without it.
  }
};

const REFRESH_AFTER_MS = 10 * 60_000;

// The line at the top of the front page: today's date, and what is new or changed since the
// reader's last visit, opening into a list. A tab left open refreshes when it is looked at again.
export function SinceLastVisit({ stories }: { stories: StoryNow[] }) {
  const router = useRouter();
  const now = useView();

  useEffect(() => {
    const at = Date.now();
    const record = visit(load(), stories, at);
    store(record);
    publish({
      date: new Intl.DateTimeFormat("en-GB", {
        weekday: "long",
        day: "numeric",
        month: "long",
      }).format(at),
      last: record.last ? whenLabel(record.last.at, at) : null,
      list: changes(stories, record.last),
      read: new Set(Object.keys(record.read).map(Number)),
    });
  }, [stories]);

  useEffect(() => {
    let loaded = Date.now();
    const look = () => {
      if (document.visibilityState !== "visible" || Date.now() - loaded < REFRESH_AFTER_MS) return;
      loaded = Date.now();
      router.refresh();
    };
    document.addEventListener("visibilitychange", look);
    window.addEventListener("focus", look);
    return () => {
      document.removeEventListener("visibilitychange", look);
      window.removeEventListener("focus", look);
    };
  }, [router]);

  const count = (kind: Change["kind"]) => now?.list.filter((c) => c.kind === kind).length ?? 0;
  const fresh = count("new");
  const moved = count("changed");
  const counts = [fresh ? `${fresh} new` : "", moved ? `${moved} changed` : ""]
    .filter(Boolean)
    .join(", ");
  const byId = new Map(stories.map((s) => [s.id, s]));
  return (
    // Room for the line from the start, so the page doesn't move when it fills in.
    <div className="mb-5 min-h-16 text-sm md:min-h-11" data-testid="since">
      {!now ? null : now.list.length ? (
        <details>
          <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-x-2">
            <span className="font-semibold">{now.date}</span>
            <span className="text-ink-muted">
              Since your last visit ({now.last}):{" "}
              <span className="font-semibold text-accent">{counts}</span>
            </span>
            <span className="underline underline-offset-4">Show</span>
          </summary>
          <ol className="mt-2 gap-x-10 border-b border-rule md:grid md:grid-cols-2 lg:grid-cols-3">
            {now.list.map((c) => {
              const s = byId.get(c.id);
              return s ? (
                <li key={c.id} className="border-t border-rule py-3">
                  <p className="meta">
                    <span className="font-semibold text-accent">
                      {c.kind === "new" ? "New" : "Changed"}
                    </span>{" "}
                    · {c.why}
                    {now.read.has(c.id) ? " · read" : ""}
                  </p>
                  <Link
                    href={`/story/${s.id}`}
                    className="quiet-link font-serif text-base font-semibold"
                  >
                    {s.headline}
                  </Link>
                </li>
              ) : null;
            })}
          </ol>
        </details>
      ) : (
        <p className="flex min-h-11 flex-wrap items-center gap-x-2">
          <span className="font-semibold">{now.date}</span>
          {now.last ? (
            <span className="text-ink-muted">Nothing new since your last visit ({now.last}).</span>
          ) : null}
        </p>
      )}
    </div>
  );
}

// On a card, after its outlets: new, changed or read.
export function StoryMark({ id }: { id: number }) {
  const now = useView();
  if (!now) return null;
  const change = now.list.find((c) => c.id === id);
  const label = change ? (change.kind === "new" ? "New" : "Changed") : null;
  const read = now.read.has(id);
  if (!label && !read) return null;
  return (
    <>
      {label ? <span className="font-semibold text-accent"> · {label}</span> : null}
      {read ? <span> · Read</span> : null}
    </>
  );
}

// On a story page: remembers, in this browser, that it was opened.
export function MarkRead({ id }: { id: number }) {
  useEffect(() => {
    store(markRead(load(), id, Date.now()));
  }, [id]);
  return null;
}
