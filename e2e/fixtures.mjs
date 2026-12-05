import { expect, test as base } from "@playwright/test";

// Fails any test that triggers a CSP violation, CORS error, uncaught exception or other
// console error. Plain 4xx responses are expected in negative tests and are not counted.
const EXPECTED_HTTP_NOISE = /Failed to load resource: the server responded with a status of (401|403|404|409|422|429)/;

export const test = base.extend({
  page: async ({ page }, use) => {
    const problems = [];
    page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
    page.on("console", (message) => {
      if (message.type() === "error" && !EXPECTED_HTTP_NOISE.test(message.text())) {
        problems.push(`console: ${message.text()}`);
      }
    });
    await use(page);
    expect(problems, "unexpected browser errors (CSP, CORS, JS)").toEqual([]);
  },
});

export { expect };