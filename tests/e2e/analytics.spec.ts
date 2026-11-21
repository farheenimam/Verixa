/* T-084: Overview analytics on the real app with the seeded demo data (scripts/seed_demo.py, see risk_charts.spec.ts).
 * Latest per PR: #1 High 7, #2 Medium 5, #3 Low 2, #4 High 8 (needs review), #5 failed, #6 High 7 (hostile text),
 * #7 High 7; #7 also has an older commit scored Medium two days ago. Every PR is by demo-dev.
 */
import { expect, test } from '@playwright/test';
import { closePages, openRisk, signIn } from './helpers';

test.afterEach(closePages);

test('analytics: developer bars click through, period, trend, scores, leaderboard and status', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await openRisk(page);
  const an = page.getByLabel('Analytics', { exact: true });
  await expect(an).toBeVisible();

  // status: 8 analyses, 6 scored of 8 finished
  const status = an.getByLabel('Analysis status');
  await expect(status).toContainText('75%');
  await expect(status).toContainText('1 review, 1 failed');

  // risk by developer: one stacked bar, a click lists its pull requests, a pull request opens in the table
  const dev = an.getByLabel('Risk by developer');
  const bar = dev.getByRole('button', { name: 'demo-dev: 4 High, 1 Medium, 1 Low' });
  await expect(bar).toBeVisible();
  await bar.click();
  await expect(bar).toHaveAttribute('aria-expanded', 'true');
  await dev.getByRole('button', { name: /#2 Update profile page/ }).click();
  await expect(page.locator('tr.risk-row.open')).toContainText('#2');

  // sort and filter
  await dev.getByLabel('Filter Risk by developer').selectOption('Low');
  await expect(dev.locator('.an-row')).toHaveCount(1);
  await dev.getByLabel('Sort Risk by developer').selectOption('name');
  await expect(dev.locator('.an-row')).toHaveCount(1);

  // module risk counts each pull request's latest analysis: payments holds #1 and #7
  await expect(an.getByLabel('Module risk').getByRole('button', { name: 'payments: 2 High, 0 Medium, 0 Low' })).toBeVisible();

  // trend: one column per day of the period; today holds the 6 latest labelled analyses, two days ago #7's older push
  const cols = an.getByLabel('Risk trend').locator('.an-col');
  await expect(cols).toHaveCount(30);
  await expect(cols.nth(29)).toHaveAttribute('aria-label', /: 4 High, 1 Medium, 1 Low$/);
  await expect(cols.nth(27)).toHaveAttribute('aria-label', /: 0 High, 1 Medium, 0 Low$/);
  await an.getByLabel('Period').selectOption('7');
  await expect(cols).toHaveCount(7);

  await expect(an.getByLabel('Risk score distribution').getByRole('img', { name: 'score 7: 3 pull requests' })).toBeVisible();

  // leaderboard: highest score first, and a click opens it
  const lead = an.getByLabel('High-risk leaderboard').getByRole('button');
  await expect(lead).toHaveCount(4);
  await expect(lead.first()).toContainText('#4');
  await lead.first().click();
  await expect(page.locator('tr.risk-row.open')).toContainText('#4');

  expect(problems).toEqual([]);  // the hostile title (#6) is text everywhere and never runs
});

test('analytics: an account with nothing analysed sees no analytics', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'other@verixa.dev', baseURL!);
  await openRisk(page);
  await expect(page.getByRole('tabpanel', { name: 'Overview' }).getByText('No pull requests analysed yet')).toBeVisible();
  await expect(page.getByLabel('Analytics', { exact: true })).toHaveCount(0);
  expect(problems).toEqual([]);
});
