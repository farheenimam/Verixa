import { defineConfig } from '@playwright/test';
import path from 'node:path';

const python = path.resolve(__dirname, '../../.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const live = process.argv.includes('--project=live');
// T-085: the scripted pull requests of agents.spec.ts are on the Pull Requests board (Re-Analyze) only for that project,
// so the other specs keep their nine
const controlled = ['--project=controlled', '--project=reanalyze'].some(arg => process.argv.includes(arg));

// T-077: accounts whose guides are all unseen, for the guide's own spec
const guide = process.argv.includes('--project=guide');

export default defineConfig({
  testDir: __dirname,
  workers: 1,               // one server and one database, and a pull request number means one situation
  timeout: 120_000,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: { screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  projects: [
    { name: 'controlled', testMatch: 'agents.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium' } },
    { name: 'live', testMatch: 'agents.live.spec.ts', timeout: 300_000, use: { baseURL: 'http://localhost:8012', browserName: 'chromium' } },
    { name: 'forgot', testMatch: 'forgot_password.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'signup', testMatch: 'signup.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'profile', testMatch: 'profile.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'risk', testMatch: 'risk_charts.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'views', testMatch: 'risk_views.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'layout', testMatch: 'risk_layout.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'prs', testMatch: 'pull_requests.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'ui', testMatch: 'ui_consistency.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'refine', testMatch: 'refinements.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'branches', testMatch: 'branches_history.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'results', testMatch: 'run_results.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'trace', testMatch: 'trace_viewer.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'runnow', testMatch: 'run_now.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'drafts', testMatch: 'drafts.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'workflow', testMatch: 'agent_workflow.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'tickets', testMatch: 'tickets.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'analytics', testMatch: 'analytics.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'library', testMatch: 'library.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'reanalyze', testMatch: 'reanalyze.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'overview', testMatch: 'speed_overview.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'team', testMatch: 'team.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'access', testMatch: 'access_jira.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'guide', testMatch: 'guide.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure' } },
    { name: 'premium', testMatch: 'premium.spec.ts', use: { baseURL: 'http://localhost:8011', browserName: 'chromium', screenshot: 'only-on-failure', viewport: { width: 1440, height: 900 } } },
  ],
  webServer: {
    command: `"${python}" tests/e2e/server.py${live ? ' --live' : controlled ? ' --scripted-pulls' : guide ? ' --show-guide' : ''}`,
    cwd: path.resolve(__dirname, '../..'),
    url: `http://localhost:${live ? 8012 : 8011}/login`,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: 'pipe',
  },
});
