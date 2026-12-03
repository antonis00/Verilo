import "server-only";
import { cacheStories, searchCards } from "@/lib/news";
import { type Block, type Follow, PER_FOLLOW } from "@/lib/follows";
import { publicClient } from "@/lib/supabase/public";
import { createClient } from "@/lib/supabase/server";

// The signed-in reader's follows, oldest first (row-level security returns only theirs).
export async function myFollows(): Promise<Follow[]> {
  const supabase = await createClient();
  const { data, error } = await supabase
    .from("reader_follows")
    .select("id, query, story_id, stories (title)")
    .order("id");
  if (error) console.error("follows failed", { code: error.code });
  return ((data ?? []) as unknown as (Follow & { stories: { title: string } | null })[]).map(
    ({ stories, ...f }) => ({ ...f, title: stories?.title }),
  );
}

// The same searches for everyone who follows the same words, so cached together.
async function byQuery(queries: string[]): Promise<[string, number[]][]> {
  "use cache";
  cacheStories();
  const { data, error } = await publicClient().rpc("followed_stories", {
    p_queries: queries,
    p_each: PER_FOLLOW + 2,
  });
  if (error) console.error("followed words failed", error.message);
  const rows = (data ?? []) as { query: string; story_id: number; rank: number }[];
  return queries.map((q) => [
    q,
    rows
      .filter((r) => r.query === q)
      .sort((a, b) => b.rank - a.rank)
      .map((r) => r.story_id),
  ]);
}

async function latestOf(stories: number[]): Promise<[number, number][]> {
  "use cache";
  cacheStories();
  const { data, error } = await publicClient().rpc("latest_of", { p_stories: stories });
  if (error) console.error("followed stories failed", error.message);
  return ((data ?? []) as { root: number; story_id: number }[]).map((r) => [r.root, r.story_id]);
}

// A block for each thing followed, with the stories it has now.
export async function followBlocks(follows: Follow[]): Promise<Block[]> {
  const queries = follows.flatMap((f) => (f.query ? [f.query] : []));
  const roots = follows.flatMap((f) => (f.story_id ? [f.story_id] : []));
  const [found, latest] = await Promise.all([
    queries.length ? byQuery(queries) : [],
    roots.length ? latestOf(roots) : [],
  ]);
  const idsByQuery = new Map(found);
  const latestByRoot = new Map(latest);
  const ids = [...new Set([...[...idsByQuery.values()].flat(), ...latestByRoot.values()])];
  const cards = new Map(
    (ids.length ? await searchCards([...ids].sort((a, b) => a - b)) : []).map((c) => [c.id, c]),
  );
  const story = (id: number) => {
    const c = cards.get(id);
    return c
      ? [{ id: c.id, headline: c.title, outlets: c.outlet_count, updated: c.last_published_at }]
      : [];
  };
  return follows.map((f): Block => {
    if (f.query) {
      return {
        key: `q${f.id}`,
        label: f.query,
        href: `/search?q=${encodeURIComponent(f.query)}&sort=newest`,
        stories: (idsByQuery.get(f.query) ?? []).flatMap(story),
      };
    }
    const now = latestByRoot.get(f.story_id!) ?? f.story_id!;
    return {
      key: `s${f.id}`,
      label: "A story you follow",
      href: `/story/${now}`,
      stories: story(now),
      note: now === f.story_id ? undefined : "Latest development",
    };
  });
}
