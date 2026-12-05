import { expect, test } from "../fixtures.mjs";
import { account, signOut, submitLogin } from "../helpers/session.mjs";

test("wrong password shows a generic error and stays on the login screen", async ({ page }) => {
  await submitLogin(page, account("requester").email, "definitely-wrong-password");
  await expect(page.getByText("Invalid credentials")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("requester signs in, keeps the session across a reload and signs out", async ({ page }) => {
  const { email } = account("requester");
  await submitLogin(page, email);
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
  await expect(page.getByRole("link", { name: /requester@example\.com/ })).toBeVisible();

  // Requesters never see staff-only navigation.
  await expect(page.getByRole("link", { name: "Users" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Analytics" })).toHaveCount(0);

  // The access token lives in memory only: the reload restores the session from the refresh cookie.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();

  await signOut(page);
  await page.goto("/#/tickets");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("protected routes redirect anonymous visitors to the login screen", async ({ page }) => {
  await page.goto("/#/users");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});