/**
 * Editing a translated pattern's original on the Edit page reshapes its
 * translation to match on save (backend/app/translation_sync.py): a
 * deleted step loses its translation and a step turned into a heading
 * keeps its translation as a heading. Neither needs the AI, so this runs
 * against the real backend without one.
 */
import { expect, request, test } from "@playwright/test";
import { API_BASE_URL, createPattern } from "./fixtures";

test.use({ storageState: "e2e/.auth/alice.json" });

test("deleting a step and turning one into a heading updates the Hebrew translation", async ({ page }) => {
  const title = `E2E Sync Pattern ${Date.now()}`;
  const instructions = { "Part 1": ["Cast on 20 stitches.", "Knit 2 rows.", "Bind off."] };
  const id = await createPattern("alice", { title, original_url: `https://example.com/e2e-sync-${Date.now()}`, instructions });

  // Give it a Hebrew translation directly (no AI in e2e).
  const api = await request.newContext({ baseURL: API_BASE_URL, storageState: "e2e/.auth/alice.json" });
  const added = await api.patch(`/api/patterns/${id}`, {
    data: {
      title,
      materials: "Test materials",
      abbreviations: "",
      instructions,
      title_he: "דוגמית סנכרון",
      materials_he: "חומרים לבדיקה",
      abbreviations_he: "",
      instructions_he: { "Part 1": { heading_he: "חלק 1", steps_he: ["לעלות 20 עיניים.", "לסרוג 2 שורות.", "לסגור."] } },
    },
  });
  expect(added.ok()).toBeTruthy();
  await api.dispose();

  await page.goto(`/pattern/${id}/edit`);
  await page.getByRole("button", { name: 'Delete step 2 of "Part 1"' }).click();
  await page.getByRole("textbox", { name: 'Step 1 of "Part 1"', exact: true }).fill("## Cast on 20 stitches.");
  await expect(page.getByText("the translation will be updated to match when you save")).toBeVisible();
  await page.getByRole("button", { name: "Save Changes" }).click();
  await expect(page).toHaveURL(new RegExp(`/pattern/${id}$`));

  const saved = await page.request.get(`${API_BASE_URL}/api/patterns/${id}`);
  const he = (await saved.json()).translations.he;
  expect(he.instructions["Part 1"].steps_he).toEqual(["## לעלות 20 עיניים.", "לסגור."]);

  await page.getByRole("button", { name: "עברית" }).click();
  await expect(page.getByRole("heading", { name: "לעלות 20 עיניים." })).toBeVisible();
  await expect(page.getByText("לסרוג 2 שורות.")).toHaveCount(0);
  await expect(page.getByText("לסגור.")).toBeVisible();
});
