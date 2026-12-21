/* T-074 gate 3 on the real app, with the real runners. scripts/verify/T-074.py starts the Demo Shop with two known bugs
 * (cart_total, checkout_500) as staging and a Jira-compatible server (tests/e2e/fake_jira.py) as the Jira fallback,
 * JIRA_BASE_URL in the app's settings. Run Now finds the real bugs, the Report Agent drafts a ticket for each, and
 * nothing reaches Jira until the tester approves one; a Jira outage keeps the approval and filing again works.
 */
import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(400_000);

const STAGING = path.resolve(__dirname, '../../staging/tests');
const JIRA = process.env.FAKE_JIRA_URL!;
const panel = (page: Page) => page.getByRole('tabpanel', { name: 'Tickets' });
const rows = (page: Page) => panel(page).locator('tr.risk-row');
const filed = async () => (await (await fetch(`${JIRA}/_issues`)).json()) as { key: string; fields: { summary: string; description: unknown } }[];

test('gate 3: real bugs get cited ticket drafts, and only an approved one is filed in Jira', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  const specs = fs.readdirSync(path.join(STAGING, 'playwright')).filter(n => n.endsWith('.spec.ts'))
    .map(name => ({ name, text: fs.readFileSync(path.join(STAGING, 'playwright', name), 'utf-8') }));
  const colName = 'demo-shop.postman_collection.json';
  const saved = await page.request.post('/api/library/apply', { data: { specs,
    collection: { name: colName, text: fs.readFileSync(path.join(STAGING, 'postman', colName), 'utf-8') } } });
  expect(saved.status(), await saved.text()).toBe(200);

  // Run Now (gate 1) for PR #1, then wait for its results: the Report Agent drafts the tickets on the way
  const started = await page.request.post('/api/runs', { data: { pr_number: 1 }, headers: { Origin: baseURL! } });
  expect(started.status(), await started.text()).toBe(202);
  await expect(async () => {
    const runs = (await (await page.request.get('/api/runs?pr_number=1')).json()).items;
    expect(runs[0].state).not.toBe('running');
  }).toPass({ timeout: 330_000, intervals: [3_000] });
  const run = (await (await page.request.get('/api/runs?pr_number=1')).json()).items[0];
  expect(run.counts.real_bug, JSON.stringify(run.steps)).toBeGreaterThanOrEqual(2);
  expect(run.steps.map((s: { text: string }) => s.text).join(' | ')).toContain('wait for your approval before anything is filed in Jira');
  expect(await filed()).toEqual([]);  // nothing reached Jira on its own

  await page.goto('/verixa_prototype.html');
  await page.locator('.rail').getByRole('button', { name: 'Test Runs' }).click();
  await page.getByRole('tablist', { name: 'Test Runs views' }).getByRole('tab', { name: 'Tickets' }).click();
  await expect(rows(page)).toHaveCount(run.counts.real_bug);
  await expect(rows(page).filter({ hasText: 'Waiting for you' })).toHaveCount(run.counts.real_bug);
  await expect(panel(page)).toContainText('wait for your decision');

  // the cart total ticket: facts from the evidence, each with the line it cites, expected against actual
  const cart = rows(page).filter({ hasText: /total/i }).first();
  await cart.click();
  await expect(panel(page)).toContainText('Facts from the evidence only');
  await expect(panel(page).locator('.ticket-claims li').first()).toBeVisible();
  expect(await panel(page).locator('.ticket-claims .cite').count()).toBeGreaterThanOrEqual(1);
  await expect(panel(page)).toContainText('Expected');
  await expect(panel(page)).toContainText('Steps to reproduce');

  // Jira is down: the approval stands, the reason is shown, and filing again works
  await fetch(`${JIRA}/_fail?times=2`, { method: 'POST' });
  await panel(page).getByLabel('Title').fill('Cart total leaves out an item');
  await panel(page).getByRole('button', { name: 'Approve and file in Jira' }).click();
  await expect(panel(page)).toContainText('Approved, but not filed', { timeout: 60_000 });
  await expect(cart).toContainText('Approved, not filed');
  expect(await filed()).toEqual([]);
  await panel(page).getByRole('button', { name: 'Try filing again' }).click();
  await expect(panel(page).getByRole('link', { name: /^QA-\d+$/ })).toBeVisible({ timeout: 60_000 });
  const issues = await filed();
  expect(issues).toHaveLength(1);
  expect(issues[0].fields.summary).toBe('Cart total leaves out an item');
  expect(JSON.stringify(issues[0].fields.description)).toMatch(/\[error:1\]/);
  await expect(cart).toContainText(issues[0].key);

  // another ticket is rejected with a reason: nothing more reaches Jira
  const otherTitle = (await rows(page).filter({ hasText: 'Waiting for you' }).first().locator('.rpr-title').textContent())!;
  const other = rows(page).filter({ hasText: otherTitle });
  await other.click();
  await panel(page).getByRole('button', { name: 'Reject…' }).click();
  await panel(page).getByLabel('Reason for rejecting the ticket').fill('Already tracked as QA-7');
  await panel(page).getByRole('button', { name: 'Reject', exact: true }).click();
  await expect(other).toContainText('Rejected', { timeout: 30_000 });
  expect(await filed()).toHaveLength(1);

  // negative: another account sees none of these tickets
  const stranger = await signIn(browser, 'other@verixa.dev', baseURL!);
  expect((await (await stranger.page.request.get('/api/tickets')).json()).items).toEqual([]);
  expect(problems).toEqual([]);
});
