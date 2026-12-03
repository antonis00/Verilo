import { expect, test, type Page } from "@playwright/test";
import { signIn, skipWizard, uniqueName } from "./sign-in";

// Dec 2026 user testing: choices were lost without a word in four ways.

const region = (page: Page, name: string) =>
  page.locator("#settings-places").getByRole("button", { name });
const preferences = async (page: Page) => {
  await page.goto("/preferences");
  await expect(page.locator("form[data-ready=true]").first()).toBeVisible();
};

test("the wizard keeps its answers through Back and a reload", async ({ page }, info) => {
  await signIn(page, `${uniqueName("keep", info.project.name)}@example.com`);
  const wizard = page.getByTestId("wizard");
  await expect(wizard).toHaveAttribute("data-ready", "true");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Africa" }).click();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("Step 3 of 5")).toBeVisible();
  await page.goBack();
  await expect(page.getByText("Step 2 of 5")).toBeVisible();
  await expect(page.getByRole("button", { name: "Africa" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.reload();
  await expect(page.getByText("Step 2 of 5")).toBeVisible();
  await expect(page.getByRole("button", { name: "Africa" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("a choice is kept when the reader leaves at once, and two tabs keep each other's", async ({
  page,
  context,
}, info) => {
  await signIn(page, `${uniqueName("tabs", info.project.name)}@example.com`);
  await skipWizard(page);
  await preferences(page);
  const other = await context.newPage();
  await preferences(other);

  await region(page, "Europe").click();
  // Straight to another page, inside the half second before it saves.
  await page.getByRole("link", { name: "Saved stories" }).first().click();
  await expect(page).toHaveURL(/\/saved$/);
  await region(other, "Africa").click();
  await expect(other.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  // This tab picked up what the first one saved.
  await expect(region(other, "Europe")).toHaveAttribute("aria-pressed", "true");

  await preferences(page);
  await expect(region(page, "Europe")).toHaveAttribute("aria-pressed", "true");
  await expect(region(page, "Africa")).toHaveAttribute("aria-pressed", "true");
});

test("signed out elsewhere or offline, a change says so and the page stays", async ({
  page,
  context,
}, info) => {
  await signIn(page, `${uniqueName("out", info.project.name)}@example.com`);
  await skipWizard(page);
  await preferences(page);

  await context.setOffline(true);
  await region(page, "Europe").click();
  await expect(page.getByRole("alert").filter({ hasText: "No connection" })).toBeVisible();
  await context.setOffline(false);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();

  await context.clearCookies();
  await region(page, "Africa").click();
  await expect(page.getByRole("alert").filter({ hasText: "signed out" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Preferences");
});

test("a signed-in reader isn't asked to sign in again", async ({ page }, info) => {
  await signIn(page, `${uniqueName("again", info.project.name)}@example.com`);
  await skipWizard(page);
  await page.goto("/sign-in?next=%2Fsaved");
  await expect(page).toHaveURL(/\/saved$/);
});
