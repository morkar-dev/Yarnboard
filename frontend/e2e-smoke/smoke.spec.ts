import { expect } from "@playwright/test";
import { test } from "./api";
import fs from "node:fs";
import { PHOTO_FILE, REQUIRED_FLAGS, SMOKE_PAGE_URL, SMOKE_PATTERN_TITLE, STATE_FILE } from "./fixtures";

const { patternId } = JSON.parse(fs.readFileSync(STATE_FILE, "utf-8")) as { patternId: number };

// Longer than the backend's 75 s AI budget (translation.py's
// TOTAL_BUDGET_SECONDS), so a failure shows the API's own error body
// rather than a client-side timeout.
const AI_TIMEOUT_MS = 120_000;

test("health: required settings are present on this deployment", async ({ api }) => {
  const response = await api.get("/api/health");
  expect(response.ok()).toBe(true);
  const { config } = (await response.json()) as { config: Record<string, boolean> };

  // Show every flag in the report, required or not.
  for (const [name, value] of Object.entries(config)) {
    test.info().annotations.push({ type: name, description: String(value) });
  }

  // `ai` (any AI provider) is newer than `gemini`: an API that hasn't
  // deployed it yet still counts when it has Gemini.
  const flags = { ...config, ai: config.ai ?? (config.groq === true || config.gemini === true) };
  const missing = REQUIRED_FLAGS.filter((flag) => flags[flag] !== true);
  expect(
    missing,
    `Not set on this deployment: ${missing.join(", ")} ` +
      `(proxy_verified false with proxy_secret true means the Worker's PROXY_SHARED_SECRET doesn't match the API's)`,
  ).toEqual([]);
});

test("site: the main address serves the app", async ({ api }) => {
  const response = await api.get("/");
  expect(response.status()).toBe(200);
  expect(await response.text()).toContain('id="root"');
});

test("site: logged-in user can open their pattern", async ({ page }) => {
  // Say why when a request behind the page fails: the page itself only
  // shows that it couldn't load. Method, path and status only -- the logs
  // are public.
  page.on("response", (response) => {
    const { pathname } = new URL(response.url());
    if (response.ok() || !pathname.startsWith("/api/")) return;
    const challenge = response.headers()["cf-mitigated"];
    console.log(
      `[smoke] ${response.request().method()} ${pathname} -> HTTP ${response.status()}` +
        (challenge ? `, cf-mitigated: ${challenge} (Cloudflare challenge)` : ""),
    );
  });
  page.on("requestfailed", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith("/api/")) {
      console.log(`[smoke] ${request.method()} ${pathname} failed: ${request.failure()?.errorText}`);
    }
  });
  await page.goto(`${SMOKE_PAGE_URL()}/pattern/${patternId}`);
  await expect(page.getByText(SMOKE_PATTERN_TITLE).first()).toBeVisible({ timeout: 30_000 });
});

test("paste text: preview parses a pattern", async ({ api }) => {
  const response = await api.post("/api/patterns/preview-text", {
    data: { text: "Coaster\n\nMaterials:\nYarn\n\nInstructions:\nRound 1: 6 sc in ring." },
  });
  expect(response.status(), await response.text()).toBe(200);
  expect((await response.json()).draft).toBeTruthy();
});

test("photo upload: the AI reads a pattern photo", async ({ api }) => {
  test.setTimeout(AI_TIMEOUT_MS + 30_000);
  const response = await api.post("/api/patterns/preview-photos", {
    multipart: {
      photos: { name: "pattern-photo.jpg", mimeType: "image/jpeg", buffer: fs.readFileSync(PHOTO_FILE) },
    },
    timeout: AI_TIMEOUT_MS,
  });
  expect(response.status(), await response.text()).toBe(200);
  const { draft } = await response.json();
  expect(JSON.stringify(draft).toLowerCase()).toContain("magic ring");
});

test("translation: the AI translates a pattern to Hebrew", async ({ api }) => {
  test.setTimeout(AI_TIMEOUT_MS + 30_000);
  const response = await api.post(`/api/patterns/${patternId}/translate`, {
    timeout: AI_TIMEOUT_MS,
  });
  expect(response.status(), await response.text()).toBe(200);
  const he = (await response.json()).pattern.translations?.he;
  expect(he?.title, "no Hebrew title came back").toBeTruthy();
});
