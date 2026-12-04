// T-074 gate 3 in a real browser, against scripts/showcase_server.py with SHOWCASE_FAKE_JIRA=1 (Jira replaced by a
// recorder that writes each filed ticket to a file). Prints one "ok"/"FAIL" line per check; exit code 1 on any FAIL.
const { chromium } = require('@playwright/test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const BASE = 'http://localhost:8013';
const FILED = path.join(os.tmpdir(), 'verixa-showcase-filed.jsonl');
const filed = () => fs.readFileSync(FILED, 'utf-8').split('\n').filter(Boolean).map(l => JSON.parse(l));
let failed = 0;
const check = (name, ok, detail = '') => { console.log((ok ? 'ok   ' : 'FAIL ') + name + (!ok && detail ? ' - ' + detail : '')); if (!ok) failed++; };

(async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));

  await page.goto(BASE + '/login');
  await page.waitForLoadState('networkidle');
  for (let i = 0; i < 8; i++) {
    await page.locator('#email').fill('showcase@verixa.dev');
    await page.locator('#password').fill('Verixa-Demo-2026');
    await page.locator('button.submit').click();
    if (await page.waitForURL('**/verixa_prototype.html**', { timeout: 3000 }).then(() => true, () => false)) break;
  }

  await page.goto(BASE + '/verixa_prototype.html#tickets');
  await page.getByRole('heading', { name: 'Jira Sync', exact: true }).waitFor({ timeout: 20000 });
  const card = title => page.locator('article.ticket', { hasText: title });
  const cart = card('Cart total ignores item quantities');
  const login = card('Login redirect loops');
  await cart.waitFor({ timeout: 15000 });
  check('two drafts wait for a decision, each with its cited claims',
        await page.locator('article.ticket').count() === 2 && await cart.locator('code.cite').count() >= 2);
  check('nothing is filed before anyone presses a button', filed().length === 0, JSON.stringify(filed()));

  // reject: a reason is required, and a rejected ticket never reaches Jira
  await login.getByRole('button', { name: 'Reject' }).click();
  await login.getByRole('button', { name: 'Confirm reject' }).click();
  await page.waitForTimeout(600);
  check('negative: reject without a reason is refused, the draft stays', await login.isVisible());
  await login.getByRole('textbox', { name: 'Why it is rejected' }).fill('flaky test on a slow network');
  await login.getByRole('button', { name: 'Confirm reject' }).click();
  await login.waitFor({ state: 'detached', timeout: 10000 }).catch(() => {});
  check('a rejected draft leaves the waiting list', await login.count() === 0);
  check('a rejected draft is never filed', filed().length === 0);

  // approve: exactly this ticket is filed, and its Jira key is shown and stored
  await cart.getByRole('button', { name: 'Approve and file' }).click();
  const link = cart.getByRole('link', { name: 'Open SHOP-43 in Jira' });
  const shown = await link.waitFor({ timeout: 15000 }).then(() => true, () => false);
  await page.getByRole('combobox', { name: 'Which tickets' }).selectOption('all');
  check('approve files the ticket and shows its Jira key', shown || await card('Cart total').getByRole('link', { name: 'Open SHOP-43 in Jira' }).isVisible());
  const sent = filed();
  check('exactly one ticket reached Jira, the approved one, in the connected project',
        sent.length === 1 && sent[0].summary.startsWith('Cart total ignores') && sent[0].project === 'SHOP', JSON.stringify(sent));
  check('the ticket sent to Jira carries its cited evidence', sent.length === 1 && /error:1/.test(sent[0].description));

  await page.reload();
  await page.getByRole('heading', { name: 'Jira Sync', exact: true }).waitFor({ timeout: 20000 });
  const items = (await (await page.request.get(BASE + '/api/tickets')).json()).items;
  const byTitle = t => items.find(x => x.summary.startsWith(t));
  check('after a reload the Jira key is stored on the ticket', byTitle('Cart total')?.jira_key === 'SHOP-43' && byTitle('Cart total')?.state === 'filed');
  check('the rejected ticket is stored as rejected, with its reason',
        byTitle('Login redirect')?.state === 'rejected' && /flaky/.test((byTitle('Login redirect')?.errors || []).join(' ')));

  // negative: approving again files nothing new
  await page.request.post(BASE + `/api/tickets/${byTitle('Cart total').id}/approve`, { headers: { Origin: BASE } });
  check('negative: approving a filed ticket again files nothing new', filed().length === 1);

  // negative: signed out, the gate refuses
  const anon = await browser.newContext();
  const res = await anon.request.post(BASE + `/api/tickets/${byTitle('Login redirect').id}/approve`, { headers: { Origin: BASE } });
  check('negative: signed out, approve is refused (401) and nothing is filed', res.status() === 401 && filed().length === 1, String(res.status()));
  check('no page error', errors.length === 0, errors.join(' | '));
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
