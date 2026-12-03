"use client";

import { useState, useTransition } from "react";
import { NO_CONNECTION } from "@/lib/attempt";
import { toggleSaved } from "@/app/story/[id]/actions";

// "Save" on a story page: keeps it in the reader's Saved list (linked from Preferences).
export function SaveStory({ storyId, saved }: { storyId: number; saved: boolean }) {
  const [isSaved, setSaved] = useState(saved);
  const [pending, startTransition] = useTransition();
  const [said, setSaid] = useState("");
  const toggle = () => {
    // Not `disabled`, which would drop the keyboard's place.
    if (pending) return;
    startTransition(async () => {
      try {
        if (await toggleSaved(storyId, !isSaved)) {
          setSaved(!isSaved);
          setSaid(isSaved ? "Removed from Saved stories." : "Added to Saved stories.");
        } else setSaid("That didn’t work. Sign in again, then try once more.");
      } catch {
        setSaid(NO_CONNECTION);
      }
    });
  };
  return (
    <>
      <button
        type="button"
        aria-pressed={isSaved}
        aria-disabled={pending}
        className="quiet-link inline-flex min-h-11 items-center text-sm font-semibold underline-offset-4 hover:underline"
        onClick={toggle}
      >
        {isSaved ? "Saved" : "Save for later"}
      </button>{" "}
      <span role="status" className="meta">
        {said}
      </span>
    </>
  );
}
