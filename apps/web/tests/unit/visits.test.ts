import { describe, expect, it } from "vitest";
import {
  changes,
  markRead,
  NEW_VISIT_AFTER_MS,
  parseVisits,
  visit,
  whenLabel,
  type StoryNow,
} from "@/lib/visits";

const T = Date.parse("2026-12-03T08:00:00Z");
const HOUR = 3_600_000;
const story = (id: number, over: Partial<StoryNow> = {}): StoryNow => ({
  id,
  first: new Date(T - 5 * HOUR).toISOString(),
  outlets: 5,
  headline: `Headline ${id}`,
  summaryAt: null,
  ...over,
});

describe("visits", () => {
  it("says nothing on a first visit, then compares with the visit before", () => {
    const first = visit(null, [story(1), story(2)], T);
    expect(changes([story(1)], first.last)).toEqual([]);

    const later = [
      story(1, { outlets: 9, headline: "Moved on" }),
      story(2, { outlets: 6 }),
      story(3, { first: new Date(T + HOUR).toISOString() }),
      story(4),
    ];
    const second = visit(first, later, T + 8 * HOUR);
    expect(changes(later, second.last)).toEqual([
      { id: 1, kind: "changed", why: "new headline, 4 more outlets" },
      { id: 3, kind: "new", why: "started since then" },
      { id: 4, kind: "new", why: "wasn’t on your page then" },
    ]);
  });

  it("keeps the same 'last time' while the visit goes on", () => {
    const first = visit(null, [story(1)], T);
    const second = visit(first, [story(1), story(2)], T + 8 * HOUR);
    const reload = visit(second, [story(1), story(2)], T + 8 * HOUR + NEW_VISIT_AFTER_MS / 2);
    expect(reload.last).toEqual(first.current);
    expect(changes([story(1), story(2)], reload.last).map((c) => c.id)).toEqual([2]);
  });

  it("notices a summary written or rewritten", () => {
    const first = visit(null, [story(1), story(2, { summaryAt: "a" })], T);
    const page = [story(1, { summaryAt: "a" }), story(2, { summaryAt: "b" })];
    const second = visit(first, page, T + 8 * HOUR);
    expect(changes(page, second.last).map((c) => c.why)).toEqual([
      "now has a summary",
      "summary rewritten",
    ]);
  });

  it("remembers what was read, and survives a damaged record", () => {
    const v = markRead(visit(null, [story(1)], T), 1, T);
    expect(parseVisits(JSON.stringify(v))!.read).toEqual({ "1": T });
    expect(parseVisits("{oops")).toBeNull();
    expect(parseVisits('{"current":5}')).toBeNull();
  });

  it("says when the last visit was", () => {
    const at = new Date(2026, 11, 3, 8, 0).getTime();
    expect(whenLabel(new Date(2026, 11, 3, 7, 5).getTime(), at)).toBe("today at 07:05");
    expect(whenLabel(new Date(2026, 11, 2, 21, 10).getTime(), at)).toBe("yesterday at 21:10");
    expect(whenLabel(new Date(2026, 10, 20, 8, 0).getTime(), at)).toBe("20 November");
  });
});
