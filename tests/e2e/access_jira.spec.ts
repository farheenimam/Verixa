/* T-103 roles and permissions and T-104 the Jira Board, on the real app. Only Jira's own answers are scripted (server.py). */
import { expect, test } from '@playwright/test';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);
test.describe.configure({ mode: 'serial' });
const APP = '/verixa_prototype.html';

test('Kanban or Scrum is chosen, and the board shows every task in its real status', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await page.goto(APP + '#risk');
  await page.locator('.rail').getByRole('button', { name: 'Jira Board', exact: true }).click();
  await page.getByRole('radio', { name: /Scrum/ }).check();
  await page.screenshot({ path: 'test-results/jira-setup.png', fullPage: true });
  await page.getByRole('button', { name: 'Connect QA Board' }).click();
  await expect(page.getByText('Scrum: Sprint 3')).toBeVisible();
  const column = (name: string) => page.getByRole('region', { name, exact: true });
  await expect(column('In Progress')).toContainText('Discount Module');
  await expect(page.getByText('Wishlist keeps')).toHaveCount(0);  // not in the sprint
  await page.getByLabel('Active sprint only').uncheck();
  await expect(column('To Do')).toContainText('Wishlist keeps');

  await column('In Progress').locator('summary').click();
  await page.getByLabel('Words that match QA-1 to tests').fill('coupon');
  await column('In Progress').getByRole('button', { name: 'Save' }).click();
  await expect(column('In Progress').locator('code')).toHaveText(['coupon']);

  // results as the server words them, to look at every kind of card
  await page.route('**/api/jira/sync', async route => {
    const res = await route.fetch(), body = await res.json();
    Object.assign(body.tasks[0], { verdict: 'failed', note: '1 of 3 related tests failed: discount code lowers the total', checked_at: new Date().toISOString() });
    Object.assign(body.tasks[3], { verdict: 'partial', note: 'No test mentions: category' });
    Object.assign(body.tasks[4], { verdict: 'passed', note: 'All 4 related tests passed', moved_at: new Date().toISOString() });
    await route.fulfill({ response: res, json: body });
  });
  await page.getByRole('button', { name: 'Refresh' }).click();
  await expect(column('In Progress')).toContainText('Tests failed');
  await page.screenshot({ path: 'test-results/jira-light.png', fullPage: true });
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.screenshot({ path: 'test-results/jira-dark.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/jira-phone.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: 'Settings' }).click();
  await page.getByRole('radio', { name: /Kanban/ }).check();
  await page.getByLabel(/File bugs in Jira automatically/).uncheck();
  await page.getByRole('button', { name: 'Save settings' }).click();
  await expect(page.getByText('Every bug waits for approval')).toBeVisible();
  expect(problems).toEqual([]);
});

test('the admin adds a member, limits what they can do, and removes them', async ({ browser, baseURL }) => {
  const admin = await signIn(browser, 'demo@verixa.dev', baseURL!), member = await signIn(browser, 'noproject@verixa.dev', baseURL!);
  await admin.page.goto(APP + '#team');
  await admin.page.getByLabel('Email or GitHub username').fill('noproject@verixa.dev');
  await admin.page.getByLabel('Role of the new member').selectOption('tester');
  await admin.page.getByRole('button', { name: 'Add member' }).click();
  await expect(admin.page.locator('.access-list')).toContainText('Invited');

  await member.page.goto(APP);
  await expect(member.page.locator('.wsbar')).toContainText('Demo Tester invited you to demo/shop with the role Tester');
  await member.page.screenshot({ path: 'test-results/access-invited.png' });
  await member.page.getByRole('button', { name: 'Join project' }).click();
  await expect(member.page.getByText('Your role here: Tester')).toBeVisible();
  const rail = member.page.locator('.rail');
  await rail.getByRole('button', { name: 'Test Runs' }).click();
  await member.page.getByLabel('Pull request number to test').fill('1');
  await expect(member.page.getByRole('button', { name: 'Run Now', exact: true })).toBeEnabled();
  await rail.getByRole('button', { name: 'Integrations' }).click();
  await expect(member.page.getByText('Demo Tester connected this project')).toBeVisible();
  await rail.getByRole('button', { name: 'Team' }).click();
  await expect(member.page.locator('.access')).toContainText('Demo Tester is the admin');
  await expect(member.page.getByRole('button', { name: 'Add member' })).toHaveCount(0);

  await admin.page.reload();
  await admin.page.getByRole('button', { name: 'Permissions of No Project' }).click();
  await admin.page.getByLabel('Run the tests').click();
  await expect(admin.page.getByLabel('Run the tests')).not.toBeChecked();
  await admin.page.getByLabel('See the Jira board').click();
  await expect(admin.page.locator('.access-list')).toContainText('Custom permissions');
  await admin.page.screenshot({ path: 'test-results/access-light.png', fullPage: true });
  await admin.page.setViewportSize({ width: 390, height: 844 });
  expect(await admin.page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await admin.page.screenshot({ path: 'test-results/access-phone.png' });

  await member.page.goto('about:blank');
  await member.page.goto(APP + '#jira');
  await expect(member.page.getByText('You do not have access to this page')).toBeVisible();
  await expect(rail.getByRole('button', { name: 'Jira Board' })).toHaveCount(0);
  await rail.getByRole('button', { name: 'Test Runs' }).click();
  await member.page.getByLabel('Pull request number to test').fill('1');
  await expect(member.page.getByRole('button', { name: 'Run Now', exact: true })).toBeDisabled();

  await admin.page.getByRole('button', { name: 'Remove No Project' }).click();
  await admin.page.getByRole('button', { name: 'Yes, remove' }).click();
  await expect(admin.page.locator('.access-list')).toContainText('Nobody else has access yet');
  await member.page.reload();
  await expect(member.page.locator('.wsbar')).toHaveCount(0);
  await expect(member.page.getByRole('heading', { name: 'Connect a repository first' })).toBeVisible();
  expect([...admin.problems, ...member.problems]).toEqual([]);
});
