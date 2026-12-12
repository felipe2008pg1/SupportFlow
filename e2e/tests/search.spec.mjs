import { readFileSync } from "node:fs";

import { expect, test } from "../fixtures.mjs";
import { account, loginStaff, seed, signOut, submitLogin } from "../helpers/session.mjs";

const API = "http://127.0.0.1:8000";

// Creates tickets straight through the API (fast, no UI) as the requester.
async function seedTickets(request, specs) {
  const login = await request.post(`${API}/auth/login`, {
    data: { email: account("requester").email, password: seed.password },
  });
  const { access_token: token } = await login.json();
  for (const data of specs) {
    const res = await request.post(`${API}/tickets`, { data, headers: { Authorization: `Bearer ${token}` } });
    expect(res.status()).toBe(201);
  }
}

test("search, sort and CSV export", async ({ page, request }) => {
  const stamp = `s${Date.now()}`;
  await seedTickets(request, [
    { title: `Alpha ${stamp}`, description: "low one", priority: "low" },
    { title: `Beta ${stamp}`, description: "high one", priority: "high" },
    { title: `Gamma ${stamp}`, description: "medium one", priority: "medium" },
    { title: `=2+2 ${stamp}`, description: "formula-looking title", priority: "low" },
  ]);
  const rows = page.locator("table tbody tr");

  await test.step("requester searches, sorts and cannot use wildcards to widen results", async () => {
    await submitLogin(page, account("requester").email);
    await expect(page.getByRole("heading", { name: "Tickets" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Export CSV" })).toHaveCount(0); // staff only

    await page.getByLabel("Search", { exact: true }).fill(stamp);
    await expect(rows).toHaveCount(4);

    await page.getByLabel("Search", { exact: true }).fill(`Beta ${stamp}`);
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Beta");

    await page.getByLabel("Search", { exact: true }).fill(stamp);
    await page.getByLabel("Sort by").selectOption({ label: "Priority: high to low" });
    await expect(rows.first()).toContainText("Beta");
    await expect(rows.nth(1)).toContainText("Gamma");
    await page.getByLabel("Sort by").selectOption({ label: "Priority: low to high" });
    await expect(rows.last()).toContainText("Beta");

    // "%" is literal text, not "match everything".
    await page.getByLabel("Search", { exact: true }).fill("%");
    await expect(page.getByText("No tickets found.")).toBeVisible();
  });

  await test.step("technician exports the filtered list as a safe CSV", async () => {
    await signOut(page); // the refresh cookie would otherwise restore the requester session
    await loginStaff(page, "tech", 1);
    await page.getByLabel("Search", { exact: true }).fill(stamp);
    await expect(rows).toHaveCount(4);

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Export CSV" }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^tickets-\d{4}-\d{2}-\d{2}\.csv$/);
    await expect(page.getByText("Exported 4 tickets.")).toBeVisible();

    const csv = readFileSync(await download.path(), "utf8");
    expect(csv.startsWith("\ufeffid,title,status,priority,requester,assignee,")).toBe(true);
    for (const word of ["Alpha", "Beta", "Gamma"]) expect(csv).toContain(`${word} ${stamp}`);
    // A requester-chosen title that looks like a formula is neutralised for spreadsheet apps.
    expect(csv).toContain(`'=2+2 ${stamp}`);
    expect(csv).not.toMatch(new RegExp(`(^|,)=2\\+2 ${stamp}`, "m"));
  });
});