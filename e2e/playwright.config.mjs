import { defineConfig, devices } from "@playwright/test";

// Every setting that changes behaviour is pinned here so the run never inherits the
// developer's shell or backend/.env.
const backendEnv = {
  DATABASE_URL: "sqlite:///./e2e.db",
  SECRET_KEY: "e2e-only-secret-key-not-for-production-0123456789",
  ENVIRONMENT: "development",
  ALLOWED_ORIGINS: "http://localhost:8080",
  ALLOWED_HOSTS: "localhost,127.0.0.1",
  MFA_REQUIRED_FOR_STAFF: "true",
  MFA_ENCRYPTION_KEY: "",
  MFA_ENCRYPTION_KEYS_PREVIOUS: "",
};

export default defineConfig({
  testDir: "./tests",
  workers: 1, // one shared database and in-memory rate limits
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:8080",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // Fresh database on every run; requires the backend dependencies (venv active locally).
      command: "python ../e2e/seed.py && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000",
      cwd: "../backend",
      env: backendEnv,
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "node static-server.mjs",
      url: "http://localhost:8080/",
      reuseExistingServer: false,
      timeout: 30_000,
    },
  ],
});