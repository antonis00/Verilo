import { expect, test } from "@playwright/test";
import { uniqueName } from "./sign-in";
import { refreshCaches, removeStory, seedStory } from "./supabase-admin";

test("the front page says what is new since the last visit, and marks what was read", async ({
  page,
}, info) => {
  const slug = uniqueName("since", info.project.name);
  const headline = `New story ${slug}`;
  try {
    const { storyId } = await seedStory(slug, headline);
    await refreshCaches(page.request);
    await page.goto("/");
    const line = page.getByTestId("since");
    await expect(line).toContainText(/day/); // today's date
    await expect(line).not.toContainText("Since");

    // As if the last visit was yesterday, before this story; one other story has grown since.
    const old = await page.evaluate((id) => {
      const v = JSON.parse(localStorage.getItem("verilo-visits")!);
      delete v.current.stories[id];
      v.current.at = Date.now() - 24 * 3_600_000;
      const other = Object.keys(v.current.stories)[0];
      v.current.stories[other].o -= 4;
      localStorage.setItem("verilo-visits", JSON.stringify(v));
      return other;
    }, String(storyId));
    await page.reload();
    await expect(line).toContainText("Since your last visit (yesterday at");
    await line.getByText("Show").click();
    await expect(line).toContainText("4 more outlets");
    await expect(line.locator(`a[href="/story/${old}"]`)).toBeVisible();

    // Opening a story marks it read, and the visit goes on.
    await line.locator(`a[href="/story/${old}"]`).click();
    await expect(page).toHaveURL(new RegExp(`/story/${old}$`));
    await expect(page.getByRole("heading", { name: "How each outlet reported it" })).toBeVisible();
    await page.goto("/");
    const card = page.getByRole("article").filter({ has: page.locator(`a[href="/story/${old}"]`) });
    await expect(card.first()).toContainText("Changed");
    await expect(card.first()).toContainText("Read");
  } finally {
    await removeStory(slug, headline);
  }
});

test("on a phone, a story's summary comes before who reported it", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the wide page has them side by side");
  await page.goto("/");
  await page.getByRole("article").first().getByRole("link").first().click();
  const brief = page.getByRole("heading", { name: "In brief" });
  const who = page.getByRole("heading", { name: "Who reported it" });
  await expect(who).toBeVisible();
  if (await brief.count()) {
    expect((await brief.boundingBox())!.y).toBeLessThan((await who.boundingBox())!.y);
  }
});
