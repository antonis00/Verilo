"use server";

import { revalidatePath } from "next/cache";
import { toggleSaved } from "@/app/story/[id]/actions";

// Takes a story off the Saved list, from that list.
export async function removeSaved(form: FormData): Promise<void> {
  await toggleSaved(Number(form.get("story")), false);
  revalidatePath("/saved");
}
