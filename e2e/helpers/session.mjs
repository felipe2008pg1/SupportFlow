import { readFileSync } from "node:fs";

import { expect } from "@playwright/test";

// Written by seed.py when the backend web server starts.
export const seed = JSON.parse(readFileSync(new URL("../.seed.json", import.meta.url), "utf8"));
export const account = (key) => seed.users[key];

export async function submitLogin(page, email, password = seed.password) {
  // The query string forces a full page load even when the URL is already /#/login (SPA hash routing).
  await page.goto(`/?e2e=${Date.now()}#/login`);
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

export async function submitSecondFactor(page, code) {
  await expect(page.getByRole("heading", { name: "Two-step verification" })).toBeVisible();
  await page.getByLabel("Code", { exact: true }).fill(code);
  await page.getByRole("button", { name: "Verify" }).click();
}

// Staff accounts are seeded with MFA; each test uses its own recovery code (single use).
export async function loginStaff(page, key, recoveryIndex) {
  const user = account(key);
  await submitLogin(page, user.email);
  await submitSecondFactor(page, user.recovery[recoveryIndex]);
  await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
}

export async function signOut(page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
}