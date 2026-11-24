/**
 * T-024 upload widget with live preview, T-025 Test Library storage and listing, on the real app (SQLite, port 8011).
 * other@verixa.dev starts with an empty library. Files go in through the page's own file inputs, as a browse would.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { closePages, signIn } from './helpers';

const STAGING = path.resolve(__dirname, '../../staging/tests');
const GOOD = fs.readFileSync(path.join(STAGING, 'playwright', 'checkout.spec.ts'), 'utf-8');
const COLLECTION = fs.readFileSync(path.join(STAGING, 'postman', 'demo-shop.postman_collection.json'), 'utf-8');
const file = (name: string, text: string, mimeType = 'text/plain') => ({ name, mimeType, buffer: Buffer.from(text) });
const saved = async (page: Page) => (await (await page.request.get('/api/session')).json());
const pane = (page: Page) => page.locator('.pane:not([hidden])');

// the tests build on each other (test 2 lists what test 1 saved): a failure skips the rest instead of misleading them.
// other@verixa.dev's library is empty on the library project's own fresh server.
test.describe.configure({ mode: 'serial' });

let page: Page;
let problems: string[] = [];
test.beforeEach(async ({ browser, baseURL }) => {
  ({ page, problems } = await signIn(browser, 'other@verixa.dev', baseURL!));
  await page.goto('/verixa_prototype.html#library');
  await expect(page.getByRole('heading', { name: /Your Test\s*Library/ })).toBeVisible({ timeout: 15_000 });
});
test.afterEach(async () => { expect(problems).toEqual([]); await closePages(); });

test('T-024 specs: live preview before import; bad specs show why and are never imported', async () => {
  await pane(page).locator('input[type=file]').setInputFiles([
    file('checkout.spec.ts', GOOD),
    file('broken.spec.ts', "test('opens the cart', async ({ page }) => { await page.goto('/cart');"),
    file('legacy.spec.js', GOOD),
  ]);
  // preview, at once and before anything is saved: the good file's tests, the bad files' reasons
  const good = pane(page).locator('article.file', { hasText: 'checkout.spec.ts' });
  await expect(good.locator('.badge')).toHaveText('New');
  await expect(good.locator('table.grid tbody tr')).toHaveCount(4);
  // each rejected file's own card says why (not the drop zone's fixed rules text)
  const broken = pane(page).locator('article.rejcard', { hasText: 'broken.spec.ts' });
  await expect(broken.locator('.badge')).toHaveText('Rejected');
  await expect(broken.locator('ul.why')).toContainText("Missing import from '@playwright/test'");
  const js = pane(page).locator('article.rejcard', { hasText: 'legacy.spec.js' });
  await expect(js.locator('.badge')).toHaveText('Rejected');
  await expect(js.locator('ul.why')).toContainText('JavaScript specs are not accepted');
  await expect(page.getByRole('tab', { name: /Playwright specs/ })).toContainText('2 rejected');
  expect((await saved(page)).specs).toEqual([]);  // negative: nothing saved before Confirm import

  await page.getByRole('button', { name: /Confirm import/ }).click();
  await expect(page.getByText('All changes saved')).toBeVisible({ timeout: 15_000 });
  expect((await saved(page)).specs.map((s: { name: string }) => s.name)).toEqual(['checkout.spec.ts']);  // rejected ones not stored
});

test('T-025 specs: stored, listed again after a reload, and deleted only on Confirm import', async () => {
  const listed = pane(page).locator('article.file', { hasText: 'checkout.spec.ts' });
  await expect(listed.locator('.badge')).toHaveText('In library', { timeout: 15_000 });
  await expect(listed.locator('table.grid tbody tr')).toHaveCount(4);
  await listed.getByRole('button', { name: 'Delete file' }).click();
  expect((await saved(page)).specs).toHaveLength(1);
  await page.getByRole('button', { name: /Confirm import/ }).click();
  await expect(page.getByText('All changes saved')).toBeVisible({ timeout: 15_000 });
  expect((await saved(page)).specs).toEqual([]);
  await page.reload();
  await expect(pane(page).locator('article.file', { hasText: 'checkout.spec.ts' })).toHaveCount(0, { timeout: 15_000 });
});

test('collection: a bad file shows why in the preview; the real one previews its requests, is saved and listed', async () => {
  await page.getByRole('tab', { name: /Postman collection/ }).click();
  await pane(page).locator('input[type=file]').setInputFiles(file('broken.json', '{"info": ', 'application/json'));
  await expect(pane(page).getByText('Not valid JSON', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: /Confirm import/ })).toBeDisabled();  // negative: nothing to import
  expect((await saved(page)).collection).toBeNull();

  await pane(page).locator('input[type=file]').setInputFiles(file('demo-shop.postman_collection.json', COLLECTION, 'application/json'));
  const card = pane(page).locator('article.file', { hasText: 'demo-shop.postman_collection.json' });
  await expect(card.locator('.badge')).toHaveText('New');
  await expect(card).toContainText('8 requests');
  await page.getByRole('button', { name: /Confirm import/ }).click();
  await expect(page.getByText('All changes saved')).toBeVisible({ timeout: 15_000 });
  expect((await saved(page)).collection.name).toBe('demo-shop.postman_collection.json');
  await page.reload();
  await page.getByRole('tab', { name: /Postman collection/ }).click();
  await expect(pane(page).locator('article.file', { hasText: 'demo-shop.postman_collection.json' }).locator('.badge')).toHaveText('In library', { timeout: 15_000 });
});
