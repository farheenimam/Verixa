/* T-086 Agent Workflow on the real app: a pull request's way through the agents and the three gates, drawn from what was
 * recorded, with the current stage raised; the page stands still under reduced motion and has no browser dialogs. */
import { expect, test, type Page } from '@playwright/test';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(120_000);

const STAGES = ['Pull request received', 'Analysis Agent', 'Manager review', 'Risk scored', 'Run Now (gate 1)', 'Test Agent',
  'Approve drafted tests (gate 2)', 'Report Agent', 'Approve ticket (gate 3)', 'Filed in Jira'];
const track = (page: Page) => page.getByRole('list', { name: /^Agent workflow of pull request \d+$/ });

async function open(page: Page) {
  await page.goto('/verixa_prototype.html');
  await page.locator('.rail').getByRole('button', { name: 'Agent Workflow' }).click();
  await expect(page.getByRole('heading', { name: 'Agent Workflow' })).toBeVisible();
}

test('the workflow of an analysed pull request follows the recorded stages and waits at gate 1', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  let dialogs = 0;
  page.on('dialog', d => { dialogs++; d.dismiss(); });
  await open(page);
  await page.getByLabel('Pull request to follow').selectOption('1');
  await expect(track(page).locator('.wf-node b')).toHaveText(STAGES);
  // the analysis scene's styles share the agents' names; they once left these cards blurred
  expect(await track(page).locator('.wf-node').evaluateAll(nodes => nodes.map(n => getComputedStyle(n).filter))).toEqual(STAGES.map(() => 'none'));

  const api = await (await page.request.get('/api/workflow?pr_number=1')).json();
  for (const s of api.stages) {  // every card shows what the server recorded, nothing more
    const node = track(page).locator('.wf-node').nth(api.stages.indexOf(s));
    await expect(node).toHaveClass(new RegExp(`\\b${s.state}\\b`));
    if (s.detail) await expect(node).toContainText(s.detail.slice(0, 40));
  }
  const gate1 = api.stages.find((s: { key: string }) => s.key === 'gate1');
  if (gate1.state === 'waiting') {
    await expect(track(page).locator('.wf-node.current')).toContainText('Run Now (gate 1)');
    await expect(track(page).locator('.wf-node.current')).toContainText('Your turn');
  }
  await expect(page.getByRole('region', { name: 'Recorded agent steps' })).toBeVisible();

  // the address keeps the page; reloading opens it again
  await expect(page).toHaveURL(/#agents$/);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Agent Workflow' })).toBeVisible();

  // negative: a pull request nobody analysed is not drawn, and a bad number is refused
  expect((await (await page.request.get('/api/workflow?pr_number=987654')).json()).found).toBe(false);
  expect((await page.request.get('/api/workflow?pr_number=-1')).status()).toBe(422);
  expect(dialogs).toBe(0);
  expect(problems).toEqual([]);
});

test('reduced motion: nothing on the workflow moves', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page);
  await expect(track(page).locator('.wf-node')).toHaveCount(10);
  const moving = await track(page).evaluate(el => [...el.querySelectorAll('*')]
    .filter(n => getComputedStyle(n).animationName !== 'none').length);
  expect(moving).toBe(0);
  expect(await track(page).evaluate(el => getComputedStyle(el).transform)).toBe('none');
  expect(problems).toEqual([]);
});
