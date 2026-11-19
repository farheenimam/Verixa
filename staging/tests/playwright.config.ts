// The Demo Shop's own Playwright setup (T-018). The Test Agent's runner brings its own config later; this one lets a
// person run the suite by hand: STAGING_BASE_URL=http://localhost:8030 npx playwright test -c staging/tests
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './playwright',
  workers: 1,
  timeout: 30_000,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: {
    baseURL: process.env.STAGING_BASE_URL || 'http://localhost:8030',
    browserName: 'chromium',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
});
