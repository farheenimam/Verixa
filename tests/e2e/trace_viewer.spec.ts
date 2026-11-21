/* T-063 Playwright Trace Viewer on the real app. scripts/verify/T-063.py starts the local Demo Shop. One uploaded spec
 * writes a page with a script and an onerror handler (both set window.top.__pwned) and then fails, so its trace holds a
 * snapshot of hostile markup. The trace opens in the viewer Verixa serves; the snapshot shows, its scripts never run.
 */
import { expect, test } from '@playwright/test';
import { closePages, signIn } from './helpers';

test.afterEach(closePages);
test.setTimeout(300_000);

const HOSTILE = "import { test, expect } from '@playwright/test';\ntest('a page with hostile markup', async ({ page }) => {\n" +
  "  await page.goto('/');\n" +
  "  await page.setContent('<h1>Trace marker 63</h1><img src=\"x\" onerror=\"window.top.__pwned = 1\"><script>window.top.__pwned = 1</script>" +
  "<a id=\"jslink\" href=\"javascript:window.top.__pwned = 1\">js link</a><svg><a href=\"javascript:window.top.__pwned = 1\"><text y=\"20\">svg link</text></a></svg>" +
  "<iframe srcdoc=\"<script>window.top.__pwned = 1</script>\"></iframe><meta http-equiv=\"refresh\" content=\"0;url=javascript:window.top.__pwned = 1\">');\n" +
  "  await expect(page.locator('#no-such-banner')).toBeVisible({ timeout: 1000 });\n});\n";

test('a failed test\'s trace opens in the Trace Viewer, snapshots shown without running their scripts', async ({ browser, baseURL }) => {
  const { page, problems } = await signIn(browser, 'demo@verixa.dev', baseURL!);
  const saved = await page.request.post('/api/library/apply', { data: { specs: [{ name: 'hostile.spec.ts', text: HOSTILE }] } });
  expect(saved.status(), await saved.text()).toBe(200);

  await page.goto('/verixa_prototype.html#tests');
  const runs = page.getByRole('tabpanel', { name: 'Test runs' });
  await runs.getByLabel('Pull request number to test').fill('1');
  await runs.getByRole('button', { name: 'Run Now' }).click();
  await expect(page.getByRole('tabpanel', { name: 'Run steps' })).toContainText('Results saved', { timeout: 280_000 });

  await page.getByRole('tablist', { name: 'Test Runs views' }).getByRole('tab', { name: 'Results and evidence' }).click();
  const results = page.getByRole('tabpanel', { name: 'Results and evidence' });
  await results.locator('tr.risk-row').filter({ hasText: 'a page with hostile markup' }).click();
  const open = results.locator('.rdetail-in').getByRole('link', { name: 'Open trace (not redacted)' });
  await expect(open).toHaveAttribute('href', /^\/trace-viewer\/index\.html\?trace=/);
  const [viewer] = await Promise.all([page.context().waitForEvent('page'), open.click()]);
  const viewerProblems: string[] = [];
  viewer.on('pageerror', e => viewerProblems.push(e.message));

  // the viewer lists the test's actions; picking the failed expect shows the page snapshot it recorded
  const action = viewer.getByText(/toBeVisible/).first();
  await expect(action).toBeVisible({ timeout: 60_000 });
  await action.click();
  await expect.poll(async () => {
    for (const f of viewer.frames()) if ((await f.locator('h1').allTextContents().catch(() => [])).includes('Trace marker 63')) return true;
    return false;
  }, { timeout: 30_000 }).toBe(true);
  // negative: the recorded script, handlers, javascript: links (also in SVG), srcdoc frame and meta refresh never run
  // inside Verixa's origin, even when the links are clicked
  for (const f of viewer.frames()) {
    const link = f.locator('#jslink');
    if (await link.count().catch(() => 0)) await link.click({ force: true }).catch(() => undefined);
  }
  await viewer.waitForTimeout(1000);
  for (const f of viewer.frames()) expect(await f.evaluate(() => (window.top as unknown as { __pwned?: number }).__pwned).catch(() => undefined)).toBeUndefined();
  expect(viewerProblems).toEqual([]);

  // negative: a crafted link cannot make the viewer load a trace from another host (connect-src 'self')
  const outside: string[] = [];
  page.context().on('request', r => { if (new URL(r.url()).hostname === 'evil.example') outside.push(r.url()); });
  const crafted = await page.context().newPage();
  await crafted.goto('/trace-viewer/index.html?trace=' + encodeURIComponent('http://evil.example/x.zip'));
  await expect(crafted.getByText(/Could not load trace/)).toBeVisible({ timeout: 30_000 });
  expect(outside).toEqual([]);
  await crafted.close();

  // negative: the trace stays behind the session; the dashboard itself still refuses to be framed
  const trace = decodeURIComponent((await open.getAttribute('href'))!.split('trace=')[1]);
  expect((await page.request.get(trace)).status()).toBe(200);
  const anonymous = await browser.newContext({ baseURL });
  expect((await anonymous.request.get(trace)).status()).toBe(401);
  await anonymous.close();
  expect((await page.request.get('/verixa_prototype.html')).headers()['x-frame-options']).toBe('DENY');
  expect((await page.request.get('/trace-viewer/index.html')).headers()['x-frame-options']).toBe('SAMEORIGIN');
  expect(problems).toEqual([]);
});
