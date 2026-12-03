// "Since your last visit": what is new or changed on the front page. Kept in this browser only
// (localStorage), so it works signed out and nothing about what someone reads is sent anywhere.
// The rules are pure and unit-tested; components/visit.tsx reads and writes the storage.

export type Seen = { o: number; h: string; s: string | null }; // outlets, headline, summary time
export type StoryNow = {
  id: number;
  first: string;
  outlets: number;
  headline: string;
  summaryAt: string | null;
};
export type Visit = { at: number; stories: Record<string, Seen> };
export type Visits = { last: Visit | null; current: Visit; read: Record<string, number> };

// A break this long starts a new visit, and what was seen before it becomes "last time".
export const NEW_VISIT_AFTER_MS = 30 * 60_000;
export const CHANGED_OUTLETS = 3; // more outlets than last time that count as a change
const KEPT = 400; // stories remembered, newest first

const trim = <T>(record: Record<string, T>): Record<string, T> =>
  Object.fromEntries(
    Object.entries(record)
      .sort(([a], [b]) => Number(b) - Number(a))
      .slice(0, KEPT),
  );

export function parseVisits(raw: string | null): Visits | null {
  try {
    const v = JSON.parse(raw ?? "null") as Visits | null;
    if (!v || typeof v !== "object" || typeof v.current?.at !== "number") return null;
    if (typeof v.current.stories !== "object" || !v.current.stories) return null;
    return { last: v.last ?? null, current: v.current, read: v.read ?? {} };
  } catch {
    return null;
  }
}

// The record after seeing a page. `last` stays what it was before this visit began.
export function visit(before: Visits | null, page: StoryNow[], now: number): Visits {
  const seen = Object.fromEntries(
    page.map((s) => [String(s.id), { o: s.outlets, h: s.headline, s: s.summaryAt }]),
  );
  if (!before) return { last: null, current: { at: now, stories: trim(seen) }, read: {} };
  const fresh = now - before.current.at > NEW_VISIT_AFTER_MS;
  const last = fresh ? before.current : before.last;
  return {
    last,
    current: { at: now, stories: trim({ ...before.current.stories, ...seen }) },
    read: trim(before.read),
  };
}

export function markRead(before: Visits | null, id: number, now: number): Visits {
  const base = before ?? { last: null, current: { at: now, stories: {} }, read: {} };
  return { ...base, read: trim({ ...base.read, [String(id)]: now }) };
}

export type Change = { id: number; kind: "new" | "changed"; why: string };

// What is different from the last visit, in the page's order. A story first reported since is
// new; one on the page then is changed when several more outlets report it, its headline moved or
// its summary was rewritten. One that was already running but not on the page then is new to the
// reader, and says so.
export function changes(page: StoryNow[], last: Visit | null): Change[] {
  if (!last) return [];
  return page.flatMap((s): Change[] => {
    const was = last.stories[String(s.id)];
    if (!was) {
      const started = Date.parse(s.first) > last.at;
      return [
        { id: s.id, kind: "new", why: started ? "started since then" : "wasn’t on your page then" },
      ];
    }
    const why: string[] = [];
    const more = s.outlets - was.o;
    if (s.summaryAt && was.s && s.summaryAt !== was.s) why.push("summary rewritten");
    else if (s.summaryAt && !was.s) why.push("now has a summary");
    if (s.headline !== was.h) why.push("new headline");
    if (more >= CHANGED_OUTLETS) why.push(`${more} more outlets`);
    return why.length ? [{ id: s.id, kind: "changed", why: why.join(", ") }] : [];
  });
}

// "today at 07:05", "yesterday at 21:10", "Monday at 08:00", "20 November".
export function whenLabel(at: number, now: number): string {
  const day = (t: number) => {
    const d = new Date(t);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  };
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" }).format(at);
  if (days <= 0) return `today at ${time}`;
  if (days === 1) return `yesterday at ${time}`;
  if (days < 7)
    return `${new Intl.DateTimeFormat("en-GB", { weekday: "long" }).format(at)} at ${time}`;
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long" }).format(at);
}
