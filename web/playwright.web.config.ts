// The web version in a real browser: its own server, on a throwaway database, with made-up people.
import { defineConfig } from '@playwright/test';

const port = Number(process.env.E2E_PORT ?? 8791);
export default defineConfig({
  testDir: 'e2e-web',
  workers: 1,                       // the tests share one server
  timeout: 30_000,
  outputDir: 'test-results/web',
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1300, height: 800 }, screenshot: 'only-on-failure', permissions: ['clipboard-read', 'clipboard-write'] },
  webServer: {
    command: `uv run --extra web python web/e2e-web/server.py ${port}`,
    cwd: '..',
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },     // so that it stops its database
  },
});
