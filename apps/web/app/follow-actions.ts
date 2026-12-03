"use server";

import { revalidatePath } from "next/cache";
import { savePreferences } from "@/app/preferences/actions";
import { getReader } from "@/lib/auth";
import { cleanQuery, MAX_FOLLOWS, QUERY_MAX, sameQuery } from "@/lib/follows";
import { topics } from "@/lib/news";
import { loadPreferences } from "@/lib/reader-preferences";
import { createClient } from "@/lib/supabase/server";

export type FollowResult = { ok: true } | { ok: false; message: string };

const SIGNED_OUT = { ok: false as const, message: "You're signed out. Sign in again to follow." };
const FAILED = { ok: false as const, message: "That didn't work just now. Try again in a moment." };

// Follow words, or a story; or stop. Each reader's own rows only (row-level security).
export async function setFollow(
  target: { query: string } | { storyId: number },
  follow: boolean,
): Promise<FollowResult> {
  const reader = await getReader();
  if (!reader) return SIGNED_OUT;
  const supabase = await createClient();
  let row: { query: string } | { story_id: number };
  if (target && "query" in target) {
    const query = cleanQuery(target.query);
    if (!query) return { ok: false, message: `Use 2 to ${QUERY_MAX} characters.` };
    row = { query };
  } else {
    const id: unknown = target?.storyId;
    if (typeof id !== "number" || !Number.isInteger(id) || id <= 0) return FAILED;
    row = { story_id: id };
  }
  const { data, error } = await supabase.from("reader_follows").select("id, query, story_id");
  if (error) return FAILED;
  const mine = (data ?? []).filter((f) =>
    "query" in row ? f.query && sameQuery(f.query, row.query) : f.story_id === row.story_id,
  );
  if (!follow) {
    if (mine.length) {
      const ids = mine.map((f) => f.id);
      const gone = await supabase.from("reader_follows").delete().in("id", ids);
      if (gone.error) return FAILED;
    }
  } else if (!mine.length) {
    if ((data ?? []).length >= MAX_FOLLOWS) {
      return { ok: false, message: `You follow ${MAX_FOLLOWS} already. Remove one first.` };
    }
    const added = await supabase.from("reader_follows").insert({ user_id: reader.id, ...row });
    // 23505: another tab followed the same a moment ago.
    if (added.error && added.error.code !== "23505") return FAILED;
  }
  revalidatePath("/", "layout");
  return { ok: true };
}

// Follow a topic, or stop, from its own page.
export async function setTopicFollow(topicId: number, follow: boolean): Promise<FollowResult> {
  const reader = await getReader();
  if (!reader) return SIGNED_OUT;
  if (!(await topics()).some((t) => t.id === topicId)) return FAILED;
  const base = (await loadPreferences(reader.id)).input;
  const rest = base.followTopics.filter((t) => t !== topicId);
  return savePreferences(
    {
      ...base,
      followTopics: follow ? [...rest, topicId] : rest,
      muteTopics: base.muteTopics.filter((t) => !follow || t !== topicId),
    },
    base,
  );
}
