/**
 * Lines an edit couldn't translate are remembered and offered for
 * translating later (POST /api/patterns/<id>/retranslate). e2e runs
 * without an AI provider, so saving a changed step leaves it untranslated
 * -- the Hebrew page then shows the notice and the Retranslate menu, and
 * asking to translate them fails cleanly, keeping them listed.
 */
import { expect, request, test } from "@playwright/test";
import { API_BASE_URL, createPattern } from "./fixtures";

test.use({ storageState: "e2e/.auth/alice.json" });

test("a step the AI couldn't translate on save is offered for translating again", async ({ page }) => {
  const title = `E2E Retranslate ${Date.now()}`;
  const instructions = { "Part 1": ["Cast on 20 stitches.", "Knit 2 rows."] };
  const id = await createPattern("alice", { title, original_url: `https://example.com/e2e-retranslate-${Date.now()}`, instructions });

  const api = await request.newContext({ baseURL: API_BASE_URL, storageState: "e2e/.auth/alice.json" });
  const base = { title, materials: "Test materials", abbreviations: "" };
  // A Hebrew translation, given directly (no AI in e2e)...
  expect((await api.patch(`/api/patterns/${id}`, {
    data: {
      ...base,
      instructions,
      title_he: "דוגמית לתרגום מחדש",
      materials_he: "חומרים לבדיקה",
      abbreviations_he: "",
      instructions_he: { "Part 1": { heading_he: "חלק 1", steps_he: ["לעלות 20 עיניים.", "לסרוג 2 שורות."] } },
    },
  })).ok()).toBeTruthy();
  // ...then a changed step, which the missing AI can't translate.
  const edited = await api.patch(`/api/patterns/${id}`, {
    data: { ...base, instructions: { "Part 1": ["Cast on 24 stitches.", "Knit 2 rows."] } },
  });
  expect(edited.ok()).toBeTruthy();
  expect((await edited.json()).pattern.translations.he.stale).toEqual({ instructions: { "Part 1": { steps: [0] } } });
  await api.dispose();

  await page.goto(`/pattern/${id}`);
  await page.getByRole("button", { name: "עברית" }).click();
  await expect(page.getByTestId("stale-lines")).toContainText("שורה אחת לא תורגמה");
  await expect(page.getByRole("button", { name: "תרגום מחדש..." })).toBeVisible();

  await page.getByRole("button", { name: "לתרגם אותן עכשיו" }).click();
  await expect(page.getByRole("status")).toBeVisible();
  await expect(page.getByTestId("stale-lines")).toBeVisible(); // still waiting

  const saved = await page.request.get(`${API_BASE_URL}/api/patterns/${id}`);
  expect((await saved.json()).translations.he.stale).toEqual({ instructions: { "Part 1": { steps: [0] } } });
});
