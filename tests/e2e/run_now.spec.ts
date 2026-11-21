/* T-046 Run Now (gate 1) on the real app. scripts/verify/T-046.py starts the local Demo Shop with two known bugs
 * (cart_total, checkout_500) and no SHOP_COMMIT, and points STAGING_BASE_URL at it. The Test Library gets the shop's own
 * specs and Postman collection plus one spec for a page that is not deployed (/coupons answers 404).
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { closePages, openRisk, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(300_000);

const STAGING = path.resolve(__dirname, '../../staging/tests');
const COUPONS = "import { test, expect } from '@playwright/test';\n" +
  "test('opens the coupons page', async ({ page }) => {\n  await page.goto('/coupons');\n" +
  "  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n";
const section = (page: Page) => page.getByRole('tabpanel', { name: 'Pull Requests' });
const prRow = (page: Page, n: number) => section(page).locator('tr.risk-row').filter({ has: page.locator(`.rpr-title b:text-is("#${n}")`) });

test('tests run on staging only after Run Now, UI and API together, with deployment pending kept apart', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  const specs = fs.readdirSync(path.join(STAGING, 'playwright')).filter(n => n.endsWith('.spec.ts'))
    .map(name => ({ name, text: fs.readFileSync(path.join(STAGING, 'playwright', name), 'utf-8') }));
  const colName = 'demo-shop.postman_collection.json';
  const saved = await page.request.post('/api/library/apply', { data: {
    specs: [...specs, { name: 'coupons.spec.ts', text: COUPONS }],
    collection: { name: colName, text: fs.readFileSync(path.join(STAGING, 'postman', colName), 'utf-8') } } });
  expect(saved.status(), await saved.text()).toBe(200);

  // nothing ran on its own: the analysis stops at gate 1
  expect((await (await page.request.get('/api/runs?pr_number=1')).json()).items).toEqual([]);

  await openRisk(page, 'Pull Requests');
  await prRow(page, 1).click();
  const button = section(page).getByRole('button', { name: /Run Now: run the tests for pull request 1 / });
  const status = section(page).locator('.runnow-status');
  await expect(status).toContainText('Nothing runs until you press Run Now');
  await button.click();
  await expect(button).toBeDisabled();
  await expect(button).toHaveText('Running…');

  // negative: a second press while it runs starts nothing
  const again = await page.request.post('/api/runs', { data: { pr_number: 1 } });
  expect(again.status()).toBe(409);

  await expect(status).toContainText('Last run', { timeout: 280_000 });
  await expect(button).toBeEnabled();
  await expect(button).toHaveText('Run Now');

  const runs = (await (await page.request.get('/api/runs?pr_number=1')).json()).items;
  expect(runs).toHaveLength(1);
  const last = runs[0];
  expect(last.state).toBe('results_ready');
  expect(last.approved_by).toBeGreaterThan(0);
  expect(last.runs.map((r: { kind: string }) => r.kind).sort()).toEqual(['newman', 'playwright']);
  expect(last.counts.passed).toBeGreaterThan(0);
  expect(last.counts.failed).toBeGreaterThan(0);       // the cart total and checkout bugs
  expect(last.counts.deployment_pending).toBe(1);      // the coupons page, never counted as failed
  const results = last.runs.flatMap((r: { results: { title: string; status: string; classification: string | null }[] }) => r.results);
  const coupons = results.find((t: { title: string }) => t.title === 'opens the coupons page');
  expect(coupons.classification).toBe('deployment_pending');
  expect(coupons.status).not.toBe('failed');
  await expect(status).toContainText(`${last.counts.passed} passed, ${last.counts.failed} failed`);
  await expect(status).toContainText('1 deployment pending');

  // negative: a pull request whose analysis failed is not waiting at gate 1, so it has no Run Now button
  await prRow(page, 5).click();
  await expect(section(page).getByRole('button', { name: /Run Now: run the tests for pull request 5 / })).toHaveCount(0);
  expect(problems).toEqual([]);
});
