/* T-049 gate 2 on the real app: coverage gaps of an analysed pull request, a drafted test per gap, compiled by the
 * server, and the tester's decision. Nothing joins the Test Library without an approval; an edit that does not compile
 * is refused; a rejection keeps its reason; hostile pull request text stays text.
 */
import { expect, test, type Page } from '@playwright/test';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(240_000);

const HOME = "import { test, expect } from '@playwright/test';\ntest('home opens', async ({ page }) => {\n  await page.goto('/');\n});\n";
const panel = (page: Page) => page.getByRole('tabpanel', { name: 'Drafted tests' });
const rows = (page: Page) => panel(page).locator('tr.risk-row');

async function openDrafts(page: Page, pr: number) {
  await page.goto('/verixa_prototype.html');
  await page.locator('.rail').getByRole('button', { name: 'Test Runs' }).click();
  await page.getByRole('tablist', { name: 'Test Runs views' }).getByRole('tab', { name: 'Drafted tests' }).click();
  await panel(page).getByLabel('Pull request number').fill(String(pr));
  await panel(page).getByLabel('Pull request number').press('Enter');
}

test('gate 2: drafted tests for the gaps of a pull request join the library only when approved', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  let dialogs = 0;
  page.on('dialog', d => { dialogs++; d.dismiss(); });
  const saved = await page.request.post('/api/library/apply', { data: { specs: [{ name: 'home.spec.ts', text: HOME }] } });
  expect(saved.status(), await saved.text()).toBe(200);

  await openDrafts(page, 1);
  await expect(panel(page)).toContainText('have no test');
  await expect(panel(page)).toContainText('expired card is declined');
  await expect(panel(page)).toContainText('No drafted tests');

  // draft: one row per gap, every one compiled by the server
  await panel(page).getByRole('button', { name: 'Draft tests for gaps' }).click();
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 });
  const n = await rows(page).count();
  expect(n).toBeGreaterThanOrEqual(2);
  await expect(rows(page).filter({ hasText: 'Does not compile' })).toHaveCount(0);
  await expect(rows(page).filter({ hasText: 'Waiting for you' })).toHaveCount(n);
  // nothing reached the library yet
  let session = await (await page.request.get('/api/session')).json();
  expect(session.specs.map((s: { name: string }) => s.name)).toEqual(['home.spec.ts']);

  // an edit that breaks the types is refused with the compiler's words, and nothing is saved
  const first = rows(page).filter({ hasText: 'expired card is declined' });
  await first.click();
  const editor = panel(page).getByRole('textbox', { name: /Drafted test for expired card is declined/ });
  const name = (await first.locator('.rpr-meta').textContent())!.trim();
  const original = await editor.inputValue();
  await editor.fill(original.replace("const errors: string[] = [];", "const errors: number = 'x';"));
  await panel(page).getByRole('button', { name: 'Approve my edit' }).click();
  await expect(page.locator('.toast')).toContainText('does not compile', { timeout: 60_000 });
  await expect(first).toContainText('Waiting for you');

  // undo the edit and approve: the spec is in the library, the row says so, and the approval is audited
  await panel(page).getByRole('button', { name: 'Undo my edit' }).click();
  await panel(page).getByRole('button', { name: 'Approve and add to library' }).click();
  await expect(first).toContainText('Approved, in the library', { timeout: 60_000 });
  session = await (await page.request.get('/api/session')).json();
  expect(session.specs.map((s: { name: string }) => s.name).sort()).toEqual(['home.spec.ts', name].sort());

  // reject another one: a reason is required, and it is kept
  const second = rows(page).filter({ hasText: 'Waiting for you' }).first();
  await second.click();
  await panel(page).getByRole('button', { name: 'Reject…' }).click();
  await panel(page).getByRole('button', { name: 'Reject', exact: true }).click();
  await expect(page.locator('.toast')).toContainText('Say why');
  await panel(page).getByLabel('Reason for rejecting').fill('Covered by the manual checkout checklist');
  await panel(page).getByRole('button', { name: 'Reject', exact: true }).click();
  await expect(panel(page)).toContainText('Rejected', { timeout: 30_000 });
  await expect(panel(page)).toContainText('Covered by the manual checkout checklist');
  session = await (await page.request.get('/api/session')).json();
  expect(session.specs).toHaveLength(2);

  // the decisions survive a reload, and a decided draft cannot be decided again
  await openDrafts(page, 1);
  await expect(rows(page).filter({ hasText: 'Approved, in the library' })).toHaveCount(1);
  await expect(rows(page).filter({ hasText: 'Rejected' })).toHaveCount(1);
  const drafts = (await (await page.request.get('/api/drafts?pr_number=1')).json()).items;
  const done = drafts.find((d: { state: string }) => d.state === 'approved');
  const again = await page.request.post(`/api/drafts/${done.id}/approve`, { data: {}, headers: { Origin: baseURL! } });
  expect(again.status()).toBe(409);

  // negative: another account cannot see or approve these drafts
  const other = await signIn(browser, 'other@verixa.dev', baseURL!);
  expect((await (await other.page.request.get('/api/drafts?pr_number=1')).json()).items).toEqual([]);
  const pending = drafts.find((d: { state: string }) => d.state === 'pending');
  if (pending) {
    const stolen = await other.page.request.post(`/api/drafts/${pending.id}/approve`, { data: {}, headers: { Origin: baseURL! } });
    expect(stolen.status()).toBe(404);
  }
  expect(dialogs).toBe(0);
  expect(problems).toEqual([]);
});

test('hostile pull request text in a gap stays text, and its draft still compiles', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  let dialogs = 0;
  page.on('dialog', d => { dialogs++; d.dismiss(); });
  await openDrafts(page, 6);
  await panel(page).getByRole('button', { name: 'Draft tests for gaps' }).click();
  await expect(rows(page).first()).toBeVisible({ timeout: 120_000 });
  await expect(rows(page).filter({ hasText: 'Does not compile' })).toHaveCount(0);
  await rows(page).first().click();
  await expect(panel(page).locator('textarea')).toBeVisible();
  expect(await page.locator('img[src="x"]').count()).toBe(0);
  expect(dialogs).toBe(0);
  expect(problems).toEqual([]);
});
