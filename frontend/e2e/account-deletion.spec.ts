import { expect, test } from "@playwright/test";
import { USERS } from "./fixtures";

const TITLE = (name: string) => `E2E Leaver ${name} Pattern`;

/** One story, in order: e2e_leaver leaves, then e2e_friend and the admin
 * each keep what they were offered. */
test("deleting an account passes its shared and community patterns on", async ({ browser }) => {
  const open = async (user: string) =>
    (await browser.newContext({ storageState: `e2e/.auth/${user}.json` })).newPage();

  const page = await open("leaver");
  await page.goto("/");
  await page.getByRole("button", { name: `Hi, ${USERS.leaver.username}` }).click();
  await page.getByRole("link", { name: "Account", exact: true }).click();
  await expect(page.getByText("1 private pattern that only you can see")).toBeVisible();
  await expect(page.getByRole("link", { name: TITLE("Shared") })).toBeVisible();
  await expect(page.getByRole("link", { name: TITLE("Community") })).toBeVisible();

  const deleteButton = page.getByRole("button", { name: "Delete my account" });
  await page.getByLabel("Your password").fill("wrong-password1");
  await expect(deleteButton).toBeDisabled();
  await page.getByLabel("I understand this can't be undone").check();
  await deleteButton.click();
  await expect(page.getByText("That password isn't right.")).toBeVisible();

  await page.getByLabel("Your password").fill(USERS.leaver.password);
  await deleteButton.click();
  await expect(page.getByText("Your account is deleted")).toBeVisible();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);

  const friend = await open("friend");
  await friend.goto("/patterns");
  await friend.getByRole("button", { name: "Notifications" }).click();
  await friend.getByText(`The owner of "${TITLE("Shared")}" deleted their account.`).click();
  await expect(friend).toHaveURL(/\/pattern\/\d+\?offer=1$/);
  // Two on the list it leaves (this one and the community one), one here.
  await expect(friend.getByText("a deleted account")).toHaveCount(1);
  await friend.getByRole("button", { name: "Move to my patterns" }).click();
  await expect(friend.getByText("Uploaded by e2e_friend")).toBeVisible();
  await expect(friend.getByText("Private", { exact: true })).toBeVisible();
  await expect(friend.getByRole("button", { name: "Move to my patterns" })).toHaveCount(0);

  const admin = await open("admin");
  await admin.goto("/patterns");
  await admin.getByRole("button", { name: "Notifications" }).click();
  await admin.getByText(`The owner of the community pattern "${TITLE("Community")}"`).click();
  await admin.getByRole("button", { name: "Take over this pattern" }).click();
  await expect(admin.getByText("Uploaded by e2e_admin")).toBeVisible();
  await expect(admin.getByText("Public", { exact: true })).toBeVisible();
});
