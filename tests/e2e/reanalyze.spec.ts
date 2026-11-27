/**
 * T-085 Re-Analyze on each pull request of the Pull Requests board; the Overview's Analyse box is gone.
 * Real app and agents (tests/e2e/server.py --scripted-pulls): GitHub and the model are scripted per pull request number,
 * so #101 answers well, #112 answers slowly and #109 cannot be read from GitHub.
 */
import { expect, test, type Page } from '@playwright/test';
import { closePages, openRisk, rowOf, signIn } from './helpers';

let page: Page;
let problems: string[] = [];
const board = (page: Page) => page.getByRole('tabpanel', { name: 'Pull Requests' });
const prRow = (page: Page, n: number) => board(page).locator('tr.risk-row').filter({ hasText: new RegExp(`#${n}(?![0-9])`) });
const button = (page: Page, n: number) => page.getByRole('button', { name: `Re-Analyze pull request ${n}`, exact: true });

test.beforeEach(async ({ browser, baseURL }) => {
  ({ page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!));
  await openRisk(page, 'Pull Requests');
});
test.afterEach(async () => { expect(problems).toEqual([]); await closePages(); });

test('the Overview has no Analyse box; every pull request on the board has Re-Analyze, analysed or not', async () => {
  await page.locator('.rnav').getByRole('tab', { name: 'Overview', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Analyse a pull request' })).toHaveCount(0);
  await expect(page.getByLabel('Pull request number')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Analyse now' })).toHaveCount(0);
  await page.locator('.rnav').getByRole('tab', { name: 'Pull Requests', exact: true }).click();
  await prRow(page, 4).click();   // analysed (seeded)
  await expect(button(page, 4)).toBeEnabled();
  await prRow(page, 4).click();
  await prRow(page, 8).click();   // never analysed
  await expect(button(page, 8)).toBeEnabled();
});

test('Re-Analyze runs the analyse API, then the board and the Overview show the new result', async () => {
  const posts: string[] = [];
  page.on('request', r => { if (r.method() === 'POST' && r.url().includes('/api/analysis/')) posts.push(new URL(r.url()).pathname + ' ' + r.postData()); });
  await expect(prRow(page, 101)).toContainText('Not analysed');
  await prRow(page, 101).click();
  await button(page, 101).click();
  await expect(page.getByText('#101 scored High')).toBeVisible({ timeout: 20_000 });
  await expect(prRow(page, 101).locator('.rbadge')).toHaveText('High');            // the board's status refreshed
  await expect(button(page, 101)).toHaveText('Re-Analyze');
  expect(posts).toEqual(['/api/analysis/analyse {"pr_number":101}']);              // the same API, called once
  await page.locator('.rnav').getByRole('tab', { name: 'Overview', exact: true }).click();
  await expect(rowOf(page, 101).locator('.rstate')).toHaveText('Scored');           // and the Overview's
});

test('one request at a time per pull request: the button waits, and a second request is refused', async () => {
  await prRow(page, 112).click();
  await button(page, 112).click();
  await expect(button(page, 112)).toBeDisabled();
  await expect(button(page, 112)).toHaveText('Analysing…');
  // negative: the same pull request asked again (another tab) while it runs is refused, nothing is started twice
  const second = await page.request.post('/api/analysis/analyse', { data: { pr_number: 112 }, headers: { origin: new URL(page.url()).origin } });
  expect(second.status()).toBe(409);
  expect((await second.json()).detail).toContain('already being analysed');
  await expect(page.getByText('#112 scored High')).toBeVisible({ timeout: 20_000 });
  await expect(button(page, 112)).toBeEnabled({ timeout: 10_000 });
  const again = await page.request.post('/api/analysis/analyse', { data: { pr_number: 112 }, headers: { origin: new URL(page.url()).origin } });
  expect(again.status()).toBe(200);                                                 // free again once it ended
});

test('an error is shown on the pull request and the button can be used again', async () => {
  await prRow(page, 109).click();
  await button(page, 109).click();
  await expect(board(page).getByRole('alert').filter({ hasText: '404 Not Found' })).toBeVisible({ timeout: 20_000 });
  await expect(button(page, 109)).toBeEnabled();
  await expect(prRow(page, 109)).toContainText('Not analysed');
});
