import { expect, test } from "../fixtures.mjs";
import { account, loginStaff, submitLogin } from "../helpers/session.mjs";

test("ticket lifecycle across requester and technician sessions", async ({ browser }) => {
  const requesterContext = await browser.newContext();
  const techContext = await browser.newContext();
  const requester = await requesterContext.newPage();
  const tech = await techContext.newPage();
  const problems = [];
  for (const page of [requester, tech]) {
    page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
    page.on("console", (message) => {
      if (message.type() === "error" && !/status of (401|403|404|409|422|429)/.test(message.text())) {
        problems.push(`console: ${message.text()}`);
      }
    });
  }
  const title = `E2E printer jam ${Date.now()}`;

  await test.step("requester opens a ticket", async () => {
    await submitLogin(requester, account("requester").email);
    await requester.getByRole("link", { name: "New ticket" }).click();
    await requester.getByLabel("Title").fill(title);
    await requester.getByLabel("Description").fill("Paper keeps jamming on the third floor printer.");
    await requester.getByLabel("Priority").selectOption({ label: "High" });
    await requester.getByRole("button", { name: "Create ticket" }).click();
    await expect(requester.getByRole("heading", { name: title })).toBeVisible();
  });

  await test.step("technician takes the ticket, changes status and priority", async () => {
    await loginStaff(tech, "tech", 0);
    await tech.getByRole("link", { name: title }).click();
    await expect(tech.getByRole("heading", { name: title })).toBeVisible();
    await tech.getByRole("button", { name: "Take ticket" }).click();
    await expect(tech.getByRole("button", { name: "Release ticket" })).toBeVisible();
    await tech.getByRole("button", { name: "Start working" }).click();
    await expect(tech.getByText("Status: Open → In progress")).toBeVisible();
    // The select saves on change (PATCH); its accessible name includes the options, so locate it by its label box.
    await tech.locator("label.inline", { hasText: /^Priority/ }).locator("select").selectOption({ label: "Critical" });
    await expect(tech.getByText("Priority: High → Critical")).toBeVisible();
  });

  await test.step("technician writes a public reply and an internal note", async () => {
    await tech.getByLabel("New comment").fill("We are on it, a replacement roller is on the way.");
    await tech.getByRole("button", { name: "Comment" }).click();
    await expect(tech.getByText("We are on it, a replacement roller is on the way.")).toBeVisible();

    await tech.getByLabel("New comment").fill("Internal: roller part number RX-77.");
    await tech.getByLabel("Internal note (hidden from the requester)").check();
    await tech.getByRole("button", { name: "Comment" }).click();
    await expect(tech.getByText("Internal: roller part number RX-77.")).toBeVisible();
  });

  await test.step("requester sees the public reply but never the internal note", async () => {
    await requester.reload();
    await expect(requester.getByRole("heading", { name: title })).toBeVisible();
    await expect(requester.getByText("We are on it, a replacement roller is on the way.")).toBeVisible();
    await expect(requester.getByText("In progress").first()).toBeVisible();
    await expect(requester.getByText("RX-77")).toHaveCount(0);
  });

  await requesterContext.close();
  await techContext.close();
  expect(problems, "unexpected browser errors (CSP, CORS, JS)").toEqual([]);
});