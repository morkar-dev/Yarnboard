/**
 * Pattern tags (difficulty, craft, type): setting them on the Edit page,
 * seeing them on the pattern and its card, and filtering and sorting the
 * Patterns page by them. Seed: "E2E English Pattern" is easy / knitting /
 * clothing; "E2E Permissions Pattern" is advanced / crochet / amigurumi.
 */
import { expect, test, type Page } from "@playwright/test";
import { createPattern, PATTERNS } from "./fixtures";

const cardFor = (page: Page, title: string) =>
  page.locator(".card").filter({ has: page.getByRole("link", { name: title }) });

test("filtering by tag narrows the list, shows the tags, and clears", async ({ page }) => {
  await page.goto("/patterns");
  await expect(cardFor(page, PATTERNS.english)).toBeVisible();

  await page.getByLabel("Craft").selectOption({ label: "Crochet" });
  await expect(page).toHaveURL(/craft=crochet/);
  await expect(cardFor(page, PATTERNS.english)).toHaveCount(0);
  const card = cardFor(page, PATTERNS.permissions);
  for (const tag of ["Crochet", "Amigurumi & toys", "Advanced"]) {
    await expect(card.getByText(tag, { exact: true })).toBeVisible();
  }

  await page.getByLabel("Type").selectOption({ label: "Clothing" });
  await expect(page.getByText("Nothing here yet.")).toBeVisible();

  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(cardFor(page, PATTERNS.english)).toBeVisible();
  await expect(cardFor(page, PATTERNS.permissions)).toBeVisible();
});

test("sorting easiest first puts tagged patterns, easiest first, before untagged ones", async ({ page }) => {
  await page.goto("/patterns");
  await page.getByLabel("Sort by").selectOption({ label: "Easiest first" });
  await expect(page).toHaveURL(/sort=difficulty/);

  const titles = await page.locator(".card .card-title").allTextContents();
  const english = titles.indexOf(PATTERNS.english);
  const permissions = titles.indexOf(PATTERNS.permissions);
  const hebrew = titles.findIndex((t) => t === PATTERNS.hebrew || t === "E2E Hebrew Pattern");
  expect(english).toBeGreaterThanOrEqual(0);
  expect(english).toBeLessThan(permissions);
  expect(permissions).toBeLessThan(hebrew);
});

test.describe("tagging a pattern", () => {
  test.use({ storageState: "e2e/.auth/alice.json" });

  test("tags set on the Edit page show on the pattern and find it in the list", async ({ page }) => {
    const title = `E2E Tagged Blanket ${Date.now()}`;
    const id = await createPattern("alice", { title, original_url: `https://example.com/e2e-tags-${Date.now()}` });

    await page.goto(`/pattern/${id}/edit`);
    await page.getByLabel("Difficulty").selectOption({ label: "Beginner" });
    await page.getByLabel("Craft").selectOption({ label: "Crochet" });
    await page.getByLabel("Type").selectOption({ label: "Blankets" });
    await page.getByRole("button", { name: "Save Changes" }).click();

    await expect(page).toHaveURL(new RegExp(`/pattern/${id}$`));
    for (const tag of ["Beginner", "Crochet", "Blankets"]) {
      await expect(page.getByText(tag, { exact: true })).toBeVisible();
    }

    await page.goto("/patterns?category=blankets&difficulty=beginner");
    await expect(cardFor(page, title)).toBeVisible();
    await expect(page.locator(".card")).toHaveCount(1);
  });
});
