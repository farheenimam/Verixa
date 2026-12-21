/* T-062 Test Runs on the real app, with the real runners. scripts/verify/T-062.py starts the local Demo Shop with two
 * known bugs (cart_total, checkout_500) and no SHOP_COMMIT. The Test Library gets the shop's specs and collection, one
 * spec for a page that is not deployed (/coupons) and one that logs a fake API key and fails.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { closePages, openRisk, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(300_000);

const STAGING = path.resolve(__dirname, '../../staging/tests');
const KEY = 'sk-' + 'Vf7Qp2Lm9Xr4Tb8Nc3Kw6Hd1Zy5Ja0Ue';
const COUPONS = "import { test, expect } from '@playwright/test';\ntest('opens the coupons page', async ({ page }) => {\n" +
  "  await page.goto('/coupons');\n  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n";
const LEAK = "import { test, expect } from '@playwright/test';\ntest('a page that logs a key', async ({ page }) => {\n" +
  `  await page.goto('/');\n  await page.evaluate(() => console.error('payment api key ${KEY} rejected'));\n` +
  "  await expect(page.locator('#no-such-banner')).toBeVisible({ timeout: 1000 });\n});\n";
const panel = (page: Page, name: string) => page.getByRole('tabpanel', { name });
const result = (page: Page, title: string) => panel(page, 'Results and evidence').locator('tr.risk-row').filter({ hasText: title });

test('Test Runs: Run Now steps as they happen, then every failed test with its screenshot, logs and trace', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  const specs = fs.readdirSync(path.join(STAGING, 'playwright')).filter(n => n.endsWith('.spec.ts'))
    .map(name => ({ name, text: fs.readFileSync(path.join(STAGING, 'playwright', name), 'utf-8') }));
  const colName = 'demo-shop.postman_collection.json';
  const saved = await page.request.post('/api/library/apply', { data: {
    specs: [...specs, { name: 'coupons.spec.ts', text: COUPONS }, { name: 'leak.spec.ts', text: LEAK }],
    collection: { name: colName, text: fs.readFileSync(path.join(STAGING, 'postman', colName), 'utf-8') } } });
  expect(saved.status(), await saved.text()).toBe(200);

  // the same template as Risk Analysis: its tab bar, page head, stat tiles and cards, with the same shading
  await openRisk(page, 'Pull Requests');
  const riskCard = await page.locator('.workspace.risk .rcard').first().evaluate(el => getComputedStyle(el).backgroundColor);
  await page.locator('.rail').getByRole('button', { name: 'Test Runs' }).click();
  const tabs = page.getByRole('tablist', { name: 'Test Runs views' });
  await expect(tabs.getByRole('tab')).toHaveText(['Test runs', 'Results and evidence', 'Run steps', 'Drafted tests', 'Tickets']);
  await expect(tabs).toHaveClass(/\brnav\b/);
  await expect(page.getByRole('heading', { name: 'Test Runs', level: 1 })).toBeVisible();
  await expect(panel(page, 'Test runs').locator('.risk-stat.rcard')).toHaveCount(4);
  const testCard = await panel(page, 'Test runs').locator('.rcard').first().evaluate(el => getComputedStyle(el).backgroundColor);
  expect(testCard).toBe(riskCard);
  await expect(panel(page, 'Test runs')).toContainText('No test runs yet');

  // Run Now from this page: its steps appear in order while it runs
  await panel(page, 'Test runs').getByLabel('Pull request number to test').fill('1');
  await panel(page, 'Test runs').getByRole('button', { name: 'Run Now' }).click();
  await expect(tabs.getByRole('tab', { name: 'Run steps' })).toHaveAttribute('aria-selected', 'true');
  const steps = panel(page, 'Run steps').locator('.live-steps li');
  await expect(steps.first()).toContainText('Run Now pressed for #1');
  await expect(panel(page, 'Run steps')).toContainText('Results saved', { timeout: 280_000 });
  const texts = await steps.allTextContents();
  const at = (words: string) => texts.findIndex(t => t.includes(words));
  for (const words of ['Run Now pressed', 'Checking which commit staging runs', 'UI tests finished', 'Running the API tests', 'API requests finished', 'Results saved'])
    expect(at(words), `${words} in ${texts.join(' | ')}`).toBeGreaterThanOrEqual(0);
  expect(at('UI tests finished')).toBeGreaterThan(at('Checking which commit'));
  expect(at('Results saved')).toBe(texts.length - 1);

  // results: failures first, each with its evidence; deployment pending kept apart, never "failed"
  await tabs.getByRole('tab', { name: 'Results and evidence' }).click();
  const rows = panel(page, 'Results and evidence').locator('tr.risk-row');
  await expect(rows.first().locator('.rbadge')).toHaveText(/Real bug|Failed|Timed out/);
  await expect(result(page, 'opens the coupons page').locator('.rbadge')).toHaveText('Deployment pending');
  await expect(result(page, 'Check out').locator('td').nth(1)).toHaveText('API');

  // T-078: the numbers above the table are the table's own, and an outcome shows only its tests
  const badges = (words: string) => rows.locator('.rbadge', { hasText: words }).count();
  const all = await rows.count(), passed = await badges('Passed'), pending = await badges('Deployment pending');
  await expect(panel(page, 'Results and evidence').locator('.tr-rate')).toHaveText(`${Math.round(passed / all * 100)}%of ${all} tests passed`);
  const only = panel(page, 'Results and evidence').getByRole('group', { name: 'Show tests by outcome' });
  await only.getByRole('button', { name: 'Passed' }).click();
  await expect(rows).toHaveCount(passed);
  await only.getByRole('button', { name: 'Not deployed' }).click();
  await expect(rows.locator('.rbadge')).toHaveText(Array(pending).fill('Deployment pending'));
  await only.getByRole('button', { name: 'All' }).click();
  await expect(rows).toHaveCount(all);

  await result(page, 'the cart total counts every item').click();
  await expect(panel(page, 'Results and evidence').locator('.tr-compare')).toContainText('Expected');
  const detail = panel(page, 'Results and evidence').locator('.rdetail-in');
  await expect(detail.locator('.ev-error')).not.toBeEmpty();
  const shot = detail.locator('img.ev-shot').first();
  await expect(shot).toBeVisible();
  expect(await shot.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  await expect(detail.getByRole('link', { name: 'Download trace (not redacted)' })).toHaveAttribute('href', /evidence\?path=/);
  const trace = await page.request.get(await detail.getByRole('link', { name: 'Download trace (not redacted)' }).getAttribute('href') as string);
  expect(trace.status()).toBe(200);
  const network = detail.locator('details.ev-block').filter({ hasText: 'Network log' }).first();
  await network.locator('summary').click();
  await expect(network.locator('.ev-log')).not.toHaveText('Loading…');

  // a key the page logged is in the console log, hidden
  await result(page, 'a page that logs a key').click();
  const leak = panel(page, 'Results and evidence').locator('.rdetail-in');
  const consoleLog = leak.locator('details.ev-block').filter({ hasText: 'Console log' }).first();
  await consoleLog.locator('summary').click();
  await expect(consoleLog.locator('.ev-log')).toContainText('payment api key');
  await expect(leak).not.toContainText(KEY);

  // negative: evidence outside what was saved, or of a run that does not exist, is not served
  const runId = (await (await page.request.get('/api/runs')).json()).items[0].runs[0].run_id;
  expect((await page.request.get(`/api/runs/${runId}/evidence?path=${encodeURIComponent('../../../.env')}`)).status()).toBe(404);
  expect((await page.request.get('/api/runs/not-a-run/evidence?path=x')).status()).toBe(404);
  expect(problems).toEqual([]);
});
