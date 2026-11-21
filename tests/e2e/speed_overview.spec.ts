/* T-083 on the real app (tests/e2e/server.py scripts the pull requests: #101 a good answer, #102 a README typo at the
 * repository root so there is no history to look up, #105 the first model hangs and the next one answers, #106 every
 * model hangs, #110 the history lookups are refused; seeded #5 failed). The step-by-step log is only on the Pull
 * Requests page; the Overview says in one line what is happening or what went wrong; the stages show a grey dash for
 * a stage that was skipped and a red cross with its message for a step that went wrong.
 */
import { expect, test, type Page } from '@playwright/test';
import crypto from 'node:crypto';
import { closePages, openRisk, rowOf, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(120_000);  // the scripted runs take up to 40 s each

const TITLES: Record<number, string> = { 101: 'Good answer', 102: 'Fix a typo', 105: 'First model hangs', 106: 'Every model hangs', 110: 'History lookups blocked' };
const overview = (page: Page) => page.getByRole('tabpanel', { name: 'Overview' });
const prsPanel = (page: Page) => page.getByRole('tabpanel', { name: 'Pull Requests' });
const live = (page: Page) => page.getByRole('tabpanel', { name: 'Live runs and logs' });
const step = (page: Page, name: string) => live(page).locator('.step').filter({ has: page.locator(`.n:text-is("${name}")`) });

async function deliver(page: Page, number: number) {
  const body = JSON.stringify({ action: 'opened', number, repository: { full_name: 'demo/shop' },
    pull_request: { number, title: TITLES[number], head: { sha: number.toString(16).padStart(7, '0') + 'a'.repeat(33), ref: `feature/${number}` },
      base: { ref: 'main' }, user: { login: 'webhook-author' } } });
  const signature = 'sha256=' + crypto.createHmac('sha256', 'e2e-only-webhook-secret-0123456789').update(body).digest('hex');
  expect((await page.request.post('/webhooks/github', { data: body, headers: { 'content-type': 'application/json',
    'x-github-event': 'pull_request', 'x-github-delivery': `t083-${number}-${Date.now()}`, 'x-hub-signature-256': signature } })).status()).toBe(202);
}

async function finished(page: Page, number: number) {
  await expect.poll(async () => {
    const feed = await (await page.request.get('/api/analysis/pull-requests')).json();
    return feed.items.find((r: { pr_number: number }) => r.pr_number === number)?.state;
  }, { timeout: 40_000 }).toMatch(/^(scored|needs_human_review|failed)$/);
}

test('the step log is on the Pull Requests page only, and the Overview row says what is happening, then the result', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await openRisk(page, 'Overview');
  await expect(page.locator('.chip', { hasText: 'Live updates on' })).toBeVisible({ timeout: 15_000 });
  await deliver(page, 106);  // every model hangs, so it stays in progress for a while

  // while it runs, the Overview row names the latest step in words, as a status
  const note = rowOf(page, 106).locator('.rstate-note');
  await expect(note).toHaveAttribute('role', 'status', { timeout: 20_000 });
  await expect(note).toContainText(/GitHub|agent|rules/i);  // a real step's words, not a placeholder
  await expect(overview(page).locator('.live-run, .proc, .live')).toHaveCount(0);  // no step log on the Overview

  // the step-by-step log is on the Pull Requests page
  await page.locator('.rnav').getByRole('tab', { name: 'Pull Requests', exact: true }).click();
  await expect(prsPanel(page).locator('.proc, .live-run').filter({ hasText: '#106' })).toContainText('Analysis agent is reading the changes');

  // when it ends, the Overview row gives the reason in words, as a warning
  await finished(page, 106);
  await page.locator('.rnav').getByRole('tab', { name: 'Overview', exact: true }).click();
  await expect(rowOf(page, 106).locator('.rstate')).toHaveText('Needs review', { timeout: 15_000 });
  await expect(note).toHaveClass(/\bwarn\b/);
  await expect(note).toContainText('no answer within');
  await expect(note).not.toHaveAttribute('role', 'status');
  await page.locator('.rnav').getByRole('tab', { name: 'Pull Requests', exact: true }).click();
  await expect(prsPanel(page).locator('.live-run', { hasText: 'PR #106' })).toHaveCount(1);  // the finished run, on its page
  await expect(prsPanel(page).locator('.proc')).toHaveCount(0);                                 // and no longer "analysing"
  expect(problems).toEqual([]);
});

test('a failed analysis shows its error on the Overview row, and a scored one shows no note', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await openRisk(page, 'Overview');
  const failed = rowOf(page, 5).locator('.rstate-note');
  await expect(failed).toHaveClass(/\berror\b/);
  await expect(failed).toHaveText('The analysis could not finish: RuntimeError');
  await expect(rowOf(page, 1).locator('.rstate-note')).toHaveCount(0);  // negative: nothing to say about a scored row
  expect(problems).toEqual([]);
});

test('stages: a grey dash for a skipped stage, a red cross with its message for a step that went wrong', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await openRisk(page, 'Live runs and logs');
  for (const n of [110, 102, 105]) await deliver(page, n);
  for (const n of [110, 102, 105]) await finished(page, n);
  await page.reload();
  await openRisk(page, 'Live runs and logs');
  const pick = live(page).getByRole('combobox', { name: 'Pull request', exact: true });

  await pick.selectOption({ label: '#110 · History lookups blocked' });  // the history lookups were refused
  await expect(step(page, 'Defect history')).toHaveClass(/\bx\b/, { timeout: 15_000 });
  await expect(step(page, 'Defect history').locator('.e')).toContainText('could not check past bug fixes');
  await expect(step(page, 'Defect history').locator('.b svg')).toHaveCount(1);  // the cross
  await expect(step(page, 'Read changes')).toHaveClass(/\bd\b/);           // the steps that worked stay green

  await pick.selectOption({ label: '#102 · Fix a typo' });  // a root change: nothing to look up, so grey, not missing
  await expect(step(page, 'Defect history')).toHaveClass(/\bn\b/, { timeout: 15_000 });
  await expect(step(page, 'Defect history').locator('.h')).toHaveText('No defect history');
  await expect(step(page, 'Defect history').locator('.e')).toHaveCount(0);
  // no connector line into the skipped stage or out of it to the next (done, so otherwise green) stage
  const lines = await step(page, 'Defect history').evaluate(el => [el, el.nextElementSibling].map(
    s => (s ? getComputedStyle(s, '::before').display : 'none')));
  expect(lines).toEqual(['none', 'none']);
  // the stage after it, shown as done (its line would be green), still has no line from the skipped stage
  const afterDone = await step(page, 'Defect history').evaluate(el => {
    const next = el.nextElementSibling as HTMLElement;
    const was = next.className;
    next.className = 'step d';
    const shown = getComputedStyle(next, '::before').display;
    next.className = was;  // leave the page as React drew it
    return shown;
  });
  expect(afterDone).toBe('none');
  const later = await step(page, 'Read changes').evaluate(el => getComputedStyle(el, '::before').display);
  expect(later).not.toBe('none');  // negative: other stages keep their lines

  // negative: one model not answering while the next one does is not a failed step
  await pick.selectOption({ label: '#105 · First model hangs' });
  await expect(step(page, 'Model')).toHaveClass(/\bd\b/, { timeout: 15_000 });
  await expect(live(page).locator('.step.x')).toHaveCount(0);

  // a finished run with no saved steps: every stage grey and "not run", never "waiting"
  await pick.selectOption({ label: '#3 · Fix a typo in the footer' });
  await expect(live(page).locator('.step.n')).toHaveCount(8);
  await expect(live(page).locator('.stepper')).not.toContainText('waiting');
  expect(problems).toEqual([]);
});
