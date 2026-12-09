/**
 * The Patterns page's per-account views -- Saved (saving and removing),
 * My uploads, Shared with me, the publicity badges and search over
 * private patterns -- plus notification settings, each against the real
 * backend.
 *
 * Logins come from global-setup's saved sessions, so this adds nothing to
 * the IP rate-limit buckets z-rate-limit.spec.ts relies on.
 */
import { expect, request, test } from "@playwright/test";
import { API_BASE_URL, PATTERNS } from "./fixtures";

const cardFor = (page: import("@playwright/test").Page, title: string) =>
  page.locator(".card").filter({ has: page.getByRole("link", { name: title }) });

test.describe("Saved", () => {
  // e2e_carol: no seed pattern is hers, and no other spec saves patterns.
  test.use({ storageState: "e2e/.auth/carol.json" });

  test("a saved pattern shows under Saved and can be removed there", async ({ page }) => {
    // The old My Saved URL lands on the Saved filter.
    await page.goto("/saved");
    await expect(page).toHaveURL(/\/patterns\?show=saved$/);
    await expect(page.getByText("Nothing here yet.")).toBeVisible();

    await page.getByRole("button", { name: "All", exact: true }).click();
    await cardFor(page, PATTERNS.english).getByRole("button", { name: "Save" }).click();
    await expect(cardFor(page, PATTERNS.english).getByRole("button", { name: "Remove from Saved" })).toBeVisible();

    // Still saved after a reload -- it's stored server-side, not in the page.
    await page.reload();
    await expect(cardFor(page, PATTERNS.english).getByRole("button", { name: "Remove from Saved" })).toBeVisible();

    await page.getByRole("button", { name: "Saved", exact: true }).click();
    await expect(page).toHaveURL(/show=saved$/);
    await expect(cardFor(page, PATTERNS.english)).toBeVisible();
    await expect(cardFor(page, PATTERNS.permissions)).toHaveCount(0);

    await cardFor(page, PATTERNS.english).getByRole("button", { name: "Remove from Saved" }).click();
    await expect(cardFor(page, PATTERNS.english)).toHaveCount(0);
    await page.reload();
    await expect(page.getByText("Nothing here yet.")).toBeVisible();
  });
});

test.describe("My uploads", () => {
  test.use({ storageState: "e2e/.auth/alice.json" });

  test("one list has public patterns and the user's own private ones, each badged", async ({ page }) => {
    await page.goto("/patterns");
    await expect(page.getByRole("heading", { name: "Patterns", level: 1 })).toBeVisible();

    await expect(cardFor(page, PATTERNS.english).getByText("Public", { exact: true })).toBeVisible();
    await expect(cardFor(page, PATTERNS.unpublished).getByText("Private", { exact: true })).toBeVisible();
    // Someone else's public pattern is in the same list.
    await expect(cardFor(page, PATTERNS.permissions)).toBeVisible();
  });

  test("the My uploads filter lists only the user's own patterns, and opens them", async ({ page }) => {
    await page.goto("/mine");
    await expect(page).toHaveURL(/\/patterns\?show=mine$/);

    await expect(cardFor(page, PATTERNS.english)).toBeVisible();
    await expect(cardFor(page, PATTERNS.unpublished)).toBeVisible();
    // Someone else's pattern (e2e_bob's) never appears here.
    await expect(page.getByRole("link", { name: PATTERNS.permissions })).toHaveCount(0);

    await page.getByRole("link", { name: PATTERNS.unpublished }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(PATTERNS.unpublished);
  });

  test("the navbar search finds the user's own private pattern", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Open search" }).click();
    await page.getByRole("searchbox").fill("Unpublished");
    await page.getByRole("searchbox").press("Enter");

    await expect(page).toHaveURL(/\/patterns\?q=Unpublished$/);
    await expect(cardFor(page, PATTERNS.unpublished)).toBeVisible();
  });

  test("a user with no uploads sees the empty state", async ({ browser }) => {
    const context = await browser.newContext({ storageState: "e2e/.auth/carol.json" });
    const page = await context.newPage();
    await page.goto("/patterns?show=mine");
    await expect(page.getByText("Nothing here yet.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Submit a pattern", exact: true })).toHaveAttribute("href", "/submit");
    await context.close();
  });
});

test.describe("Shared with me", () => {
  // e2e_bob: e2e_alice shares two private patterns with him in the seed.
  test.use({ storageState: "e2e/.auth/bob.json" });

  test("a pattern shared with you is in the list, badged, and under its filter", async ({ page }) => {
    await page.goto("/shared-with-me");
    await expect(page).toHaveURL(/\/patterns\?show=shared$/);

    const card = cardFor(page, PATTERNS.editableShared);
    await expect(card.getByText("Shared with you")).toBeVisible();
    await expect(card.getByText("Private", { exact: true })).toBeVisible();
    // Bob's own pattern isn't "shared with" him.
    await expect(cardFor(page, PATTERNS.permissions)).toHaveCount(0);
  });

  test("a guest gets no filters and only public patterns", async ({ browser }) => {
    // Explicitly empty: a bare newContext() would inherit bob's session.
    const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
    const page = await context.newPage();
    await page.goto("/patterns");
    await expect(cardFor(page, PATTERNS.english)).toBeVisible();
    await expect(page.getByRole("button", { name: "Shared with me", exact: true })).toHaveCount(0);
    await expect(cardFor(page, PATTERNS.editableShared)).toHaveCount(0);
    await expect(cardFor(page, PATTERNS.unpublished)).toHaveCount(0);
    await context.close();
  });
});

test.describe("navbar", () => {
  test("Home is in the navbar and opens the home page", async ({ page }) => {
    await page.goto("/patterns");
    await page.getByRole("link", { name: "Home", exact: true }).first().click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("link", { name: "Patterns", exact: true }).first()).toBeVisible();
  });

  test("the old Community URL lands on Patterns, keeping the search", async ({ page }) => {
    await page.goto("/community?q=English");
    await expect(page).toHaveURL(/\/patterns\?q=English$/);
    await expect(cardFor(page, PATTERNS.english)).toBeVisible();
  });
});

test.describe("notification settings", () => {
  // e2e_admin: e2e_carol's settings are a fixture notifications.spec.ts
  // depends on, so this test toggles someone else's.
  test.use({ storageState: "e2e/.auth/admin.json" });

  test("each switch saves on its own and survives a reload", async ({ page }) => {
    await page.goto("/settings/notifications");
    const updatedEmail = page.locator("#pattern_updated-email");
    const updatedInApp = page.locator("#pattern_updated-in-app");
    const sharedEmail = page.locator("#pattern_shared-email");

    // Defaults: everything on.
    await expect(updatedEmail).toBeChecked();
    await expect(updatedInApp).toBeChecked();
    await expect(sharedEmail).toBeChecked();

    const saved = page.waitForResponse(
      (res) => res.url().endsWith("/api/notification-settings") && res.request().method() === "PATCH",
    );
    await updatedEmail.uncheck();
    expect((await saved).ok()).toBe(true);

    await page.reload();
    await expect(page.locator("#pattern_updated-email")).not.toBeChecked();
    // Only that one switch changed.
    await expect(page.locator("#pattern_updated-in-app")).toBeChecked();
    await expect(page.locator("#pattern_shared-email")).toBeChecked();

    // And the server agrees, not just the page.
    const api = await request.newContext({ baseURL: API_BASE_URL, storageState: "e2e/.auth/admin.json" });
    const settings = await (await api.get("/api/notification-settings")).json();
    expect(settings.pattern_updated).toEqual({ email: false, in_app: true });
    await api.dispose();

    // Turn it back on.
    await page.locator("#pattern_updated-email").check();
    await page.reload();
    await expect(page.locator("#pattern_updated-email")).toBeChecked();
  });
});
