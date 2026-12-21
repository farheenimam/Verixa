import { expect, type Browser, type BrowserContext, type Page } from '@playwright/test';
import os from 'node:os';
import path from 'node:path';

export const PASSWORD = 'Verixa-Demo-2026';
const sessions = new Map<string, Awaited<ReturnType<ReturnType<Browser['newContext']> extends Promise<infer C> ? C['storageState'] : never>>>();

/** A page signed in through the real login form. Logs in once per account, so the login rate limit is not what gets tested. */
export async function signIn(browser: Browser, email: string, baseURL: string): Promise<{ page: Page; problems: string[] }> {
  if (!sessions.has(email)) {
    const context = await browser.newContext({ baseURL });
    const page = await context.newPage();
    await page.goto('/login');
    await page.waitForLoadState('networkidle');
    // The form can still be starting up after the page has loaded, so it is tried again until a login really goes through
    await expect(async () => {
      await page.locator('#email').fill(email);
      await page.locator('#password').fill(PASSWORD);
      await page.locator('button.submit').click();
      await page.waitForURL('**/verixa_prototype.html**', { timeout: 10_000 });
    }).toPass({ timeout: 60_000 });  // a busy computer can need this long to check a password
    sessions.set(email, await context.storageState());
    await context.close();
  }
  const context = await browser.newContext({ baseURL, storageState: sessions.get(email) });
  opened.push(context);
  const page = await context.newPage();
  const problems = watch(page);
  return { page, problems };
}

const opened: BrowserContext[] = [];

/** Closes the pages of a finished test, because a page left open keeps polling the server. */
export async function closePages() {
  await Promise.all(opened.splice(0).map(context => context.close()));
}

/** Records anything a user should never see: an alert from injected script, a page error or a blocked resource. */
export function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on('dialog', dialog => { problems.push('alert: ' + dialog.message()); dialog.dismiss(); });
  page.on('pageerror', error => problems.push('page error: ' + error.message));
  page.on('console', message => {
    const text = message.text();
    // Web fonts come from Google, which the test machine may not reach. An expected 4xx or 5xx is the test's own doing.
    if (message.type() === 'error' && !/fonts\.g|Failed to load resource/.test(text)) problems.push('console: ' + text);
    if (/Content Security Policy/i.test(text)) problems.push('blocked by the page policy: ' + text);
  });
  return problems;
}

// T-096: Pull requests is the first view now; most Risk tests work on the Overview, so that is the default here
export async function openRisk(page: Page, view: 'Pull Requests' | 'Overview' | 'Dependency graph' | 'Live runs and logs' = 'Overview') {
  await page.goto('/verixa_prototype.html#risk');
  await expect(page.getByRole('heading', { name: 'Risk Analysis' })).toBeVisible({ timeout: 15_000 });
  await page.getByRole('tab', { name: view, exact: true }).click();
  await expect(page.getByRole('tab', { name: view, exact: true })).toHaveAttribute('aria-selected', 'true');
}

// T-096: the Overview's table; the Pull Requests section has its own rows, kept in the page while hidden
const overview = (page: Page) => page.getByRole('tabpanel', { name: 'Overview' });
const row = (page: Page, number: number) => page.locator('tr.risk-row', { hasText: `#${number}` }).filter({
  has: page.locator(`.rpr-title b:text-is("#${number}")`),
});
export const rowOf = (page: Page, number: number) => overview(page).locator(row(page, number));

/** The expanded details of a row. Details always sit in the row right after it, inside the same tbody. */
export const detailOf = (page: Page, number: number) =>
  overview(page).locator('tbody', { has: row(page, number) }).locator('.rdetail');

// T-085: Re-Analyze on the pull request's row of the Pull Requests board, then back to the Overview, where the new
// analysis opens when it is done
export async function analyse(page: Page, number: number, stay = false) {
  await page.locator('.rnav').getByRole('tab', { name: 'Pull Requests', exact: true }).click();
  const row = page.getByRole('tabpanel', { name: 'Pull Requests' }).locator('tr.risk-row').filter({ hasText: new RegExp(`#${number}(?![0-9])`) });
  const button = page.getByRole('button', { name: `Re-Analyze pull request ${number}`, exact: true });
  await expect(row).toBeVisible({ timeout: 15_000 });  // the first open reads the list from GitHub
  if ((await row.getAttribute('aria-expanded')) !== 'true') await row.click();
  // The request went out before the view changes. Not the Analysing… label: a fast answer takes it away before it is seen
  const sent = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/api/analysis/analyse'));
  await button.click();
  await sent;
  if (stay) return;  // the caller checks the board itself
  await page.locator('.rnav').getByRole('tab', { name: 'Overview', exact: true }).click();
}

export async function feed(page: Page) {
  const response = await page.request.get('/api/analysis/pull-requests');
  expect(response.status()).toBe(200);
  return response.json();
}

export const tracePath = (name: string) => path.join(os.tmpdir(), `${name}-trace.jsonl`);
