import { expect, test } from "../fixtures.mjs";
import { account, signOut, submitLogin, submitSecondFactor } from "../helpers/session.mjs";
import { currentStep, totp } from "../helpers/totp.mjs";

test("staff enrol MFA at first login, then need a second factor every time", async ({ page }) => {
  const { email } = account("newtech");

  // 1. No session yet: the login ends in the mandatory enrolment screen with a QR code.
  await submitLogin(page, email);
  await expect(page.getByRole("heading", { name: "Set up two-step verification" })).toBeVisible();
  await expect(page.locator("svg.qr")).toBeVisible();
  const secret = (await page.locator(".secret").innerText()).trim();
  expect(secret).toMatch(/^[A-Z2-7]{32}$/);

  // 2. A wrong code is refused; the right one enables MFA and shows the recovery codes once.
  await page.getByLabel("6-digit code").fill("000000");
  await page.getByRole("button", { name: "Confirm and enable" }).click();
  await expect(page.getByText("Invalid code")).toBeVisible();
  await page.getByLabel("6-digit code").fill(totp(secret));
  await page.getByRole("button", { name: "Confirm and enable" }).click();
  await expect(page.getByRole("heading", { name: "MFA enabled" })).toBeVisible();
  const recovery = await page.locator(".recovery-codes li").allInnerTexts();
  expect(recovery).toHaveLength(10);
  await page.getByRole("button", { name: "I saved the codes, continue" }).click();
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
  await signOut(page);

  // 3. Next login: password alone is not enough. Wrong code fails, a fresh TOTP window succeeds
  //    (the enrolment code's window is already used, so the next one is taken).
  await submitLogin(page, email);
  await submitSecondFactor(page, "000000");
  await expect(page.getByText("Invalid credentials")).toBeVisible();
  await page.getByLabel("Code", { exact: true }).fill(totp(secret, currentStep() + 1));
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
  await signOut(page);

  // 4. A recovery code works once and only once.
  await submitLogin(page, email);
  await submitSecondFactor(page, recovery[0]);
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
  await signOut(page);
  await submitLogin(page, email);
  await submitSecondFactor(page, recovery[0]);
  await expect(page.getByText("Invalid credentials")).toBeVisible();

  // 5. Staff under the policy cannot switch MFA off themselves.
  await submitLogin(page, email);
  await submitSecondFactor(page, recovery[1]);
  await page.getByRole("link", { name: /newtech@example\.com/ }).click();
  await expect(page.getByText(/Recovery codes left: 8/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Disable MFA" })).toHaveCount(0);
});