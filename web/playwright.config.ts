// The app in a real browser, on the demo's made-up content. It never opens your own: other port, other data folder.
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { defineConfig } from '@playwright/test';

const port = Number(process.env.E2E_PORT ?? 8790);
export default defineConfig({
  testDir: 'e2e',
  workers: 1,                       // the tests share one server
  timeout: 20_000,
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1300, height: 800 }, screenshot: 'only-on-failure' },
  webServer: {
    command: `uv run --no-sync desk demo --no-open --port ${port} --sync-minutes 0`,
    cwd: '..',
    env: { XDG_DATA_HOME: mkdtempSync(`${tmpdir()}/desk-e2e-`) },
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
  },
});
