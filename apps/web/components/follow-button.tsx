"use client";

import { useState, useTransition } from "react";
import { setFollow, setTopicFollow, type FollowResult } from "@/app/follow-actions";
import { attempt } from "@/lib/attempt";

// "Follow" on a search, a section or a story.
export function FollowButton({
  query,
  storyId,
  topicId,
  label,
  following,
  plain = false,
}: {
  query?: string;
  storyId?: number;
  topicId?: number;
  label: string; // what is followed, for the button: "Cyprus", "this story"
  following: boolean;
  plain?: boolean; // a text link, beside another one
}) {
  const [on, setOn] = useState(following);
  const [said, setSaid] = useState("");
  const [pending, startTransition] = useTransition();
  const toggle = () => {
    if (pending) return;
    startTransition(async () => {
      const next = !on;
      const result: FollowResult = await attempt<FollowResult>(() =>
        topicId !== undefined
          ? setTopicFollow(topicId, next)
          : setFollow(storyId !== undefined ? { storyId } : { query: query ?? "" }, next),
      );
      if (result.ok) {
        setOn(next);
        setSaid(next ? "Followed. Its news is on your front page." : "No longer followed.");
      } else setSaid(result.message);
    });
  };
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
      <button
        type="button"
        aria-pressed={on}
        aria-disabled={pending}
        onClick={toggle}
        className={
          plain
            ? "quiet-link inline-flex min-h-11 items-center text-sm font-semibold underline-offset-4 hover:underline"
            : "chip"
        }
      >
        {on ? `Following ${label}` : `Follow ${label}`}
      </button>
      <span role="status" className="meta">
        {said}
      </span>
    </span>
  );
}
