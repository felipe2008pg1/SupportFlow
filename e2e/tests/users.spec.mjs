import { expect, test } from "../fixtures.mjs";
import { loginStaff, signOut, submitLogin } from "../helpers/session.mjs";

test("admin creates and deactivates a user, who then cannot sign in", async ({ page }) => {
  const email = "created.by.e2e@example.com";
  const password = "A-long-initial-password-1";

  await loginStaff(page, "admin", 0);
  await page.getByRole("link", { name: "Users" }).click();
  await expect(page.getByRole("heading", { name: "Users" })).toBeVisible();

  await page.getByText("New user", { exact: true }).click();
  await page.getByLabel("E-mail").last().fill(email);
  await page.getByLabel("Initial password (12 to 128 characters)").fill(password);
  await page.getByLabel("Role").last().selectOption({ label: "Requester" });
  await page.getByRole("button", { name: "Create user" }).click();
  await expect(page.getByText(`User ${email} created.`)).toBeVisible();

  // Deactivate through the management panel (PATCH, then every session is revoked).
  const row = page.getByRole("row", { name: new RegExp(email.replace(/\./g, "\\.")) });
  await row.getByRole("button", { name: "Manage" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Deactivate user" }).click();
  await expect(page.getByText("User deactivated and sessions revoked.")).toBeVisible();
  await signOut(page);

  await submitLogin(page, email, password);
  await expect(page.getByText("Invalid credentials")).toBeVisible();
});