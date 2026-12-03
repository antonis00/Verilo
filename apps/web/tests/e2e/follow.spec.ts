import { expect, test } from "@playwright/test";
import { signIn, skipWizard, uniqueName } from "./sign-in";
import { refreshCaches, removeStory, removeTopic, seedStory, seedTopic } from "./supabase-admin";

// Follow what you can search for, a story and a topic; each has its place on the front page.
test("a reader follows words, a story and a topic, and finds them on the front page", async ({
  page,
}, info) => {
  const slug = uniqueName("follow", info.project.name);
  const word = `qix${slug.replace(/[^a-z0-9]/g, "")}`;
  const headline = `Harbour ${word} reopens`;
  const other = `Followed story ${slug}`;
  const topicSlug = uniqueName("ftopic", info.project.name);
  try {
    const topic = await seedTopic(topicSlug, `Topic ${topicSlug}`);
    await seedStory(slug, headline);
    const { storyId } = await seedStory(`${slug}-s`, other, { topicId: topic });
    await refreshCaches(page.request);

    // Signed out: an invitation to sign in, not a dead button.
    await page.goto(`/search?q=${word}`);
    await expect(page.getByRole("link", { name: `Sign in to follow “${word}”` })).toBeVisible();

    await signIn(page, `${slug}@example.com`);
    await skipWizard(page);
    await page.goto(`/search?q=${word}`);
    await expect(page.getByRole("link", { name: headline })).toBeVisible();
    await page.getByRole("button", { name: `Follow “${word}”` }).click();
    await expect(page.getByRole("button", { name: `Following “${word}”` })).toBeVisible();

    await page.goto(`/story/${storyId}`);
    await page.getByRole("button", { name: "Follow this story" }).click();
    await expect(page.getByRole("button", { name: "Following this story" })).toBeVisible();

    await page.goto(`/topic/${topicSlug}`);
    await page.getByRole("button", { name: `Follow Topic ${topicSlug}` }).click();
    await expect(page.getByRole("button", { name: `Following Topic ${topicSlug}` })).toBeVisible();

    // Each story once: in its block, or among the first four.
    await page.goto("/");
    const main = page.locator("main");
    await expect(main.getByRole("link", { name: headline }).first()).toBeVisible();
    await expect(main.getByRole("link", { name: other }).first()).toBeVisible();
    await expect(main.getByRole("link", { name: other })).toHaveCount(1);

    // Preferences list the words and the story, and Remove stops following.
    await page.goto("/preferences");
    const follows = page.locator("#follows[data-ready=true]");
    await expect(follows.getByRole("listitem")).toHaveCount(2);
    await follows.getByLabel("Follow", { exact: true }).fill("nothing about this zzqq");
    await follows.getByRole("button", { name: "Follow", exact: true }).click();
    await expect(follows.getByRole("listitem")).toHaveCount(3);
    await follows.getByRole("button", { name: `Stop following ${word}` }).click();
    await expect(follows.getByRole("listitem")).toHaveCount(2);
    await page.goto("/");
    await expect(page.getByText(/Nothing in the last four days about nothing about/)).toBeVisible();
  } finally {
    await removeStory(slug, headline);
    await removeStory(`${slug}-s`, other);
    await removeTopic(topicSlug);
  }
});
