// README screenshots: signs in to the showcase server (scripts/showcase_server.py, port 8013) through the real login
// form and captures the main screens into docs/media. Run by scripts/readme_screenshots.py.
const { chromium } = require('@playwright/test');
const path = require('node:path');

const BASE = 'http://localhost:8013';
const OUT = path.resolve(__dirname, '../../docs/media');

async function settle(page) {
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(1200);  // card entry animations end
}

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2,
                                             colorScheme: 'dark', reducedMotion: 'reduce' });
  const page = await context.newPage();
  const problems = [];
  page.on('pageerror', e => problems.push(e.message));

  await page.goto(BASE + '/login');
  await page.waitForLoadState('networkidle');
  let signedIn = false;
  for (let i = 0; i < 8 && !signedIn; i++) {  // the form can still be starting after the page loads
    await page.locator('#email').fill('showcase@verixa.dev');
    await page.locator('#password').fill('Verixa-Demo-2026');
    await page.locator('button.submit').click();
    signedIn = await page.waitForURL('**/verixa_prototype.html**', { timeout: 3000 }).then(() => true, () => false);
  }
  if (!signedIn) {
    await page.screenshot({ path: path.join(OUT, 'login-debug.png') });
    throw new Error('could not sign in; see docs/media/login-debug.png');
  }

  const shots = [];
  async function shot(name, open) {
    await open();
    await settle(page);
    const file = path.join(OUT, name);
    await page.screenshot({ path: file });
    shots.push(name);
  }

  await shot('risk-overview.png', async () => {
    await page.goto(BASE + '/verixa_prototype.html#risk');
    await page.getByRole('heading', { name: 'Risk Analysis', exact: true }).waitFor({ timeout: 20000 });
    await page.getByRole('tab', { name: 'Overview', exact: true }).click();
  });

  await shot('pull-requests.png', async () => {
    await page.getByRole('tab', { name: 'Pull Requests', exact: true }).click();
    const row = page.locator('tr.risk-row', { hasText: 'Apply coupon before tax at checkout' }).first();
    await row.waitFor({ timeout: 20000 });
    await row.click();
  });

  await shot('test-runs.png', async () => {
    await page.goto(BASE + '/verixa_prototype.html#tests');
    await page.getByRole('heading', { name: 'Test Runs', exact: true }).waitFor({ timeout: 20000 });
    await page.getByRole('tab', { name: 'Results and evidence', exact: true }).click();
    await page.getByRole('combobox', { name: 'Show' }).selectOption('all');
  });

  await shot('jira-sync.png', async () => {
    await page.goto(BASE + '/verixa_prototype.html#tickets');
    await page.getByRole('heading', { name: 'Jira Sync', exact: true }).waitFor({ timeout: 20000 });
    await page.getByRole('combobox', { name: 'Which tickets' }).selectOption('all');
  });

  await browser.close();
  console.log('saved: ' + shots.join(', '));
  if (problems.length) { console.log('page errors: ' + problems.join(' | ')); process.exit(1); }
})().catch(e => { console.error(e); process.exit(1); });
