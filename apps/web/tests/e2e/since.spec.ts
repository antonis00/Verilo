import { expect, test } from "@playwright/test";
import { uniqueName } from "./sign-in";
import { refreshCaches, removeStory, seedStory, seedSummary } from "./supabase-admin";

test("the front page says what is new since the last visit, and marks what was read", async ({
  page,
}, info) => {
  const slug = uniqueName("since", info.project.name);
  const headline = `Story seen before ${slug}`;
  try {
    const { storyId } = await seedStory(slug, headline);
    await refreshCaches(page.request);
    // Only the visible one counts: while a replacement streams in, a hidden copy can be there too.
    const line = page.getByTestId("since").filter({ visible: true });
    // A cache refreshed by another test can take a moment to have the new story.
    await expect(async () => {
      await page.goto("/");
      await expect(line).toContainText(/day/, { timeout: 2000 }); // today's date
      await expect
        .poll(
          () =>
            page.evaluate(
              () =>
                Object.keys(
                  JSON.parse(localStorage["verilo-visits"] ?? "{}").current?.stories ?? {},
                ).length,
            ),
          { timeout: 2000 },
        )
        .toBeGreaterThan(0);
    }).toPass({ timeout: 20_000 });
    await expect(line).not.toContainText("Since");

    // As if the last visit was yesterday, and one story has grown since: this test's own, or,
    // where busier news leaves no room for it, whichever leads.
    const grown = await page.evaluate((mine) => {
      const v = JSON.parse(localStorage["verilo-visits"]);
      const id = mine in v.current.stories ? mine : Object.keys(v.current.stories)[0];
      v.current.at = Date.now() - 24 * 3_600_000;
      v.current.stories[id].o -= 4;
      localStorage["verilo-visits"] = JSON.stringify(v);
      return id;
    }, String(storyId));
    await page.reload();
    await expect(line).toContainText("Since your last visit (yesterday at");
    await line.getByText("Show").click();
    await expect(line).toContainText(/\d more outlets/);

    // Opening a story marks it read, and the visit goes on.
    await line.locator(`a[href="/story/${grown}"]`).click();
    await expect(page).toHaveURL(new RegExp(`/story/${grown}$`));
    await expect(page.getByRole("heading", { name: "How each outlet reported it" })).toBeVisible();
    await page.goto("/");
    const card = page
      .getByRole("article")
      .filter({ has: page.locator(`a[href="/story/${grown}"]`), visible: true });
    await expect(card.first()).toContainText("Changed");
    await expect(card.first()).toContainText("Read");
  } finally {
    await removeStory(slug, headline);
  }
});

test("on a phone, a story's summary comes before who reported it", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the wide page has them side by side");
  const slug = uniqueName("order", info.project.name);
  const headline = `Order on a phone ${slug}`;
  try {
    const { storyId, articleIds } = await seedStory(slug, headline);
    await seedSummary(storyId, [{ text: "The point.", article_ids: [articleIds[0]] }]);
    await refreshCaches(page.request);
    await page.goto(`/story/${storyId}`);
    const brief = page.getByRole("heading", { name: "In brief" });
    const who = page.getByRole("heading", { name: "Who reported it" });
    await expect(who).toBeVisible();
    expect((await brief.boundingBox())!.y).toBeLessThan((await who.boundingBox())!.y);
  } finally {
    await removeStory(slug, headline);
  }
});
