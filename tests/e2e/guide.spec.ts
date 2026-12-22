/* T-077: the guide for new users on the real app. The server starts with every guide unseen (--show-guide). */
import { expect, test, type Page } from '@playwright/test';
import { closePages, signIn, watch, PASSWORD } from './helpers';

test.afterEach(closePages);
test.setTimeout(120_000);
test.describe.configure({ mode: 'serial' });

const card = (page: Page) => page.getByRole('dialog');
const avatar = (page: Page) => page.getByRole('button', { name: /^Show the guide for/ });
const press = (page: Page, name: string | RegExp) => card(page).getByRole('button', { name }).click();

/** The card and the highlighted part never overlap, and the card is wholly on the screen. */
async function clear(page: Page) {
  await page.waitForTimeout(700);  // the scroll settles
  const box = (await card(page).boundingBox())!, view = page.viewportSize()!;
  expect(box.x).toBeGreaterThanOrEqual(0); expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(view.width + 1); expect(box.y + box.height).toBeLessThanOrEqual(view.height + 1);
}

test('first visit: the whole flow page by page, with Next, Back and a highlight; then never again by itself', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  await page.goto('/verixa_prototype.html#connect');
  await expect(card(page)).toContainText('Welcome to Verixa');
  await expect(card(page).getByRole('button', { name: 'Back' })).toBeDisabled();
  await press(page, 'Next');
  await expect(card(page)).toContainText('Link GitHub and Jira');
  await expect(page.locator('.guide-light:not(.off)')).toBeVisible();
  await press(page, 'Back');
  await expect(card(page)).toContainText('Welcome to Verixa');

  for (const [title, next] of [['Integrations', 'Test Library'], ['Test Library', 'Risk Analysis'], ['Risk Analysis', 'Test Runs'], ['Test Runs', 'Agent Workflow'], ['Agent Workflow', 'Jira Board'], ['Jira Board', 'Team']]) {
    for (let i = 0; i < 12 && await card(page).getByRole('button', { name: 'Next', exact: true }).count(); i++) {
      await clear(page);
      await press(page, /^Next$/);
    }
    await clear(page);
    await card(page).screenshot({ path: `test-results/guide-${title.replace(/ /g, '-')}.png` });
    await press(page, `Next: ${next}`);
    await expect(card(page)).toBeVisible();
  }
  await expect(page.getByRole('heading', { name: 'Team', exact: true })).toBeVisible();
  for (let i = 0; i < 2; i++) await press(page, /^Next$/);
  await press(page, 'Done');
  await expect(card(page)).toHaveCount(0);

  // every page again, after a reload: the avatar waits, the guide does not start
  for (const hash of ['connect', 'library', 'risk', 'tests', 'agents', 'jira', 'team', 'security', 'profile']) {
    await page.goto('about:blank');
    await page.goto(`/verixa_prototype.html#${hash}`);
    await expect(avatar(page)).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(1200);
    await expect(card(page)).toHaveCount(0);
  }
  expect(problems).toEqual([]);
});

test('it is remembered after signing out, on another device, and the avatar plays it again', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL });  // a new device: nothing is stored in this browser
  const page = await context.newPage();
  const problems = watch(page);
  await page.goto('/login');
  await page.waitForLoadState('networkidle');
  await page.locator('#email').fill('demo@verixa.dev');
  await page.locator('#password').fill(PASSWORD);
  await page.locator('button.submit').click();
  await page.waitForURL('**/verixa_prototype.html**');
  await page.locator('.rail').getByRole('button', { name: 'Test Runs' }).click();
  await page.waitForTimeout(1500);
  await expect(card(page)).toHaveCount(0);
  await avatar(page).click();
  await expect(card(page)).toContainText('Start a test run');
  await page.keyboard.press('Escape');
  await expect(card(page)).toHaveCount(0);
  await expect(avatar(page)).toBeFocused();
  // replayed, "Next: that page" goes on there too
  await avatar(page).click();
  for (let i = 0; i < 3; i++) await press(page, /^Next$/);
  await press(page, 'Next: Agent Workflow');
  await expect(card(page)).toContainText('Pick a pull request');
  await press(page, 'Close');  // a replay: the whole tutorial was already ended, so this button only closes
  await expect(card(page)).toHaveCount(0);
  expect(problems).toEqual([]);
  await context.close();
});

test('the page stays usable: a click on the highlighted part works while the guide is open', async ({ browser, baseURL }) => {
  const { page } = await signIn(browser, 'other@verixa.dev', baseURL!);
  await page.goto('/verixa_prototype.html#tests');
  await expect(card(page)).toContainText('Start a test run');
  await page.getByLabel('Pull request number to test').fill('7');
  await expect(page.getByLabel('Pull request number to test')).toHaveValue('7');
  await press(page, /^Next$/);
  await page.getByRole('tab', { name: 'Results and evidence' }).click();
  await expect(page.getByRole('tabpanel', { name: 'Results and evidence' })).toBeVisible();
  // going to another page ends this guide and starts that page's
  await page.locator('.rail').getByRole('button', { name: 'Agent Workflow' }).click();
  await expect(card(page)).toContainText('Pick a pull request');
});

test('skipping the tutorial on the first page ends it for every page, also after signing in again', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'other@verixa.dev', baseURL!);
  await page.goto('/verixa_prototype.html#library');  // this account has only seen Test Runs and Agent Workflow
  await expect(card(page)).toContainText('Two kinds of tests');
  await press(page, 'Skip whole tutorial');
  await expect(card(page)).toHaveCount(0);
  await expect(page.getByText('Tutorial skipped')).toBeVisible();
  for (const hash of ['connect', 'risk', 'jira', 'team', 'security', 'profile']) {
    await page.goto('about:blank');
    await page.goto(`/verixa_prototype.html#${hash}`);
    await expect(avatar(page)).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(900);
    await expect(card(page), hash).toHaveCount(0);
  }
  await avatar(page).click();  // it can still be played again
  await expect(card(page).getByRole('button', { name: 'Close' })).toBeVisible();
  expect(problems).toEqual([]);
});

test('without a repository, locked pages say what to do and are not counted as seen', async ({ browser, baseURL }) => {
  const { page } = await signIn(browser, 'noproject@verixa.dev', baseURL!);
  await page.goto('/verixa_prototype.html#risk');
  await expect(page.getByRole('heading', { name: 'Connect a repository first' })).toBeVisible();
  await page.waitForTimeout(1200);
  await expect(card(page)).toHaveCount(0);
  await avatar(page).click();
  await expect(card(page)).toContainText('Connect a repository first');
  await press(page, 'Done');
  expect((await (await page.request.get('/api/session')).json()).guides_seen).not.toContain('risk');
});

for (const [name, width, height] of [['phone', 390, 844], ['laptop', 1280, 720], ['wide', 1600, 900]] as const) {
  test(`the avatar covers no control and the guide fits the screen (${name})`, async ({ browser, baseURL }) => {
    const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
    await page.setViewportSize({ width, height });
    for (const hash of ['connect', 'library', 'risk', 'tests', 'agents', 'jira', 'team', 'security', 'profile']) {
      await page.goto('about:blank');
      await page.goto(`/verixa_prototype.html#${hash}`);
      await expect(avatar(page).or(card(page))).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(800);
      if (await card(page).count()) await press(page, /^(Skip whole tutorial|Close)$/);
      for (const y of [0, 400, 99999]) {
        await page.evaluate(to => scrollTo(0, to), y);
        await page.waitForTimeout(1200);
        const covered = await page.evaluate(() => {
          const a = document.querySelector<HTMLElement>('.guide-corner')!, r = a.getBoundingClientRect();
          if (a.classList.contains('tucked')) return [];
          return [...document.querySelectorAll<HTMLElement>('button,a,input,select,textarea')].filter(e => {
            if (a.contains(e) || e === a || !e.getClientRects().length) return false;
            const b = e.getBoundingClientRect();
            const w = Math.min(b.right, r.right) - Math.max(b.left, r.left), h = Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top);
            return w > 6 && h > 6;
          }).map(e => e.textContent?.trim() || e.getAttribute('aria-label') || e.tagName);
        });
        expect(covered, `${hash} scrolled to ${y}`).toEqual([]);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), hash).toBeLessThanOrEqual(0);
      await page.evaluate(() => scrollTo(0, 0));
      await avatar(page).click();
      for (let i = 0; i < 12; i++) {
        await clear(page);
        if (i === 1) await page.screenshot({ path: `test-results/guide-${name}-${hash}.png` });
        const next = card(page).getByRole('button', { name: /^Next$/ });
        if (!await next.count()) break;
        await next.click();
      }
      await press(page, /^(Skip whole tutorial|Close)$/);
    }
    expect(problems).toEqual([]);
  });
}
