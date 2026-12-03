// What a reader follows beyond topics and outlets: words ("Cyprus", "Arsenal"), or one developing
// story. Pure, so the rules are unit-tested.

export const MAX_FOLLOWS = 20;
export const QUERY_MIN = 2;
export const QUERY_MAX = 60;
export const PER_FOLLOW = 3;
export const TOPIC_BLOCKS = 6;

export type Follow = { id: number; query: string | null; story_id: number | null; title?: string };

// Words as they are kept: one line, no doubled spaces. Null when there's nothing to search for.
export function cleanQuery(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const q = raw.replace(/\s+/g, " ").trim();
  if (q.length < QUERY_MIN || q.length > QUERY_MAX) return null;
  return /[\p{L}\p{N}]{2}/u.test(q) ? q : null;
}

export const sameQuery = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();

export type BlockStory = { id: number; headline: string; outlets: number; updated: string };
export type Block = {
  key: string;
  label: string;
  href: string;
  stories: BlockStory[];
  note?: string;
};

// The blocks in order, each story once on the page: the ones a reader named themselves first, then
// their topics. What has nothing new is returned apart, so it can be said in one line.
export function arrange(
  blocks: Block[],
  taken: Set<number>,
): { blocks: Block[]; quiet: string[]; used: Set<number> } {
  const used = new Set<number>();
  const kept: Block[] = [];
  const quiet: string[] = [];
  for (const b of blocks) {
    const stories = b.stories
      .filter((s) => !taken.has(s.id) && !used.has(s.id))
      .slice(0, PER_FOLLOW);
    if (stories.length) {
      stories.forEach((s) => used.add(s.id));
      kept.push({ ...b, stories });
    } else if (!b.stories.length) quiet.push(b.label);
  }
  return { blocks: kept, quiet, used };
}
