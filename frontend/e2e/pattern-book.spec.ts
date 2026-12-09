/**
 * A pattern's book: set on the Edit page, shown as a badge on the pattern
 * that links to every pattern from that book, and offered as a filter on
 * the Patterns page. Book names are unique per run, so other tests' data
 * doesn't affect the lists.
 */
import { expect, test, type Page } from "@playwright/test";
import { createPattern } from "./fixtures";

const cardFor = (page: Page, title: string) =>
  page.locator(".card").filter({ has: page.getByRole("link", { name: title }) });

test.use({ storageState: "e2e/.auth/alice.json" });

test("a book set on the Edit page links to and filters its patterns", async ({ page }) => {
  const run = Date.now();
  const book = `E2E Big Book of Hats ${run}`;
  const first = `E2E Book Beanie ${run}`;
  const second = `E2E Book Beret ${run}`;
  const other = `E2E Not From A Book ${run}`;
  const firstId = await createPattern("alice", { title: first, original_url: `https://example.com/e2e-book-1-${run}` });
  const secondId = await createPattern("alice", { title: second, original_url: `https://example.com/e2e-book-2-${run}` });
  await createPattern("alice", { title: other, original_url: `https://example.com/e2e-book-3-${run}` });

  for (const id of [firstId, secondId]) {
    await page.goto(`/pattern/${id}/edit`);
    await page.getByLabel("Book").fill(book);
    await page.getByRole("button", { name: "Save Changes" }).click();
    await expect(page).toHaveURL(new RegExp(`/pattern/${id}$`));
  }

  // The badge on the pattern page leads to every pattern from that book.
  await page.getByRole("link", { name: new RegExp(book) }).click();
  await expect(page).toHaveURL(/\/patterns\?book=/);
  await expect(page.getByLabel("Book")).toHaveValue(book);
  await expect(cardFor(page, first)).toBeVisible();
  await expect(cardFor(page, second)).toBeVisible();
  await expect(page.locator(".card")).toHaveCount(2);

  // The same filter from the Patterns page's own controls.
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(cardFor(page, other)).toBeVisible();
  await page.getByLabel("Book").selectOption({ label: book });
  await expect(page.locator(".card")).toHaveCount(2);
  await expect(cardFor(page, other)).toHaveCount(0);

  // The search box finds patterns by their book, too.
  await page.goto(`/patterns?q=${encodeURIComponent(`Big Book of Hats ${run}`)}`);
  await expect(page.locator(".card")).toHaveCount(2);
});
