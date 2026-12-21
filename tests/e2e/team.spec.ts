/* T-100: the Team page on the real app, and light as the first theme. Only GitHub's and Jira's answers are scripted (server.py). */
import { expect, test } from '@playwright/test';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);

test('light is the default, and a saved dark choice stays', async ({ browser, baseURL }) => {
  const page = await (await browser.newContext({ baseURL, colorScheme: 'dark' })).newPage();
  for (const path of ['/', '/login', '/privacy']) {
    await page.goto(path);
    await expect(page.locator('html'), path).toHaveAttribute('data-theme', 'light');
  }
  await page.evaluate(() => localStorage.setItem('verixa-theme', 'dark'));
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.context().close();
});

test('one team from GitHub and Jira, in both themes and on a phone', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await page.goto('/verixa_prototype.html#risk');
  await page.locator('.rail').getByRole('button', { name: 'Team', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Team', exact: true })).toBeVisible();
  const row = (name: string) => page.locator('.team-table tbody tr', { hasText: name });
  await expect(row('Grace Hopper')).toHaveCount(1);
  await expect(row('Grace Hopper')).toContainText('grace-h');
  await expect(row('Grace Hopper')).toContainText('Developers');
  await expect(row('Grace Hopper')).toContainText('Matched by name');
  await expect(row('Priya Nair')).toContainText('Not on the repository');
  await expect(row('Demo Dev')).toContainText('Not listed in Jira');
  await expect(row('qa-reviewers')).toContainText('Jira group');
  await page.screenshot({ path: 'test-results/team-light.png', fullPage: true });
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.screenshot({ path: 'test-results/team-dark.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/team-phone.png' });
  await page.reload();  // the address keeps the page
  await expect(page.getByRole('heading', { name: 'Team', exact: true })).toBeVisible();
  expect(problems).toEqual([]);
});
