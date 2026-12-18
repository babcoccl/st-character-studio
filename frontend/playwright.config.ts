import { defineConfig } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
const baseURL = "http://127.0.0.1:18787";
export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL,
    viewport: { width: 1440, height: 940 },
    launchOptions: { executablePath: process.env.CHROME_PATH },
  },
  webServer: {
    command:
      (process.platform === "win32"
        ? ".venv\\Scripts\\python.exe"
        : ".venv/bin/python") + " backend/serve.py",
    cwd: "..",
    url: baseURL,
    env: {
      STUDIO_DATA_DIR: join(tmpdir(), randomUUID()),
      STUDIO_HOST: "127.0.0.1",
      STUDIO_PORT: "18787",
      MOCK_EXTERNAL: "1",
    },
  },
});
