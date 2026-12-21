// Shared helpers for capturing Verixa's real screens at 2x resolution.
const path = require('path'), crypto = require('crypto'), fs = require('fs');
const APP = path.resolve(__dirname, '..');
const { chromium } = require(path.join(APP, 'tests/e2e/node_modules/@playwright/test'));
const URL = 'http://localhost:8050', OUT = path.join(__dirname, 'capture');
async function open(theme = 'dark') {
  const browser = await chromium.launch();
  const state = path.join(__dirname, 'build/state.json');
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 810 }, deviceScaleFactor: 2, colorScheme: theme, baseURL: URL, ...(fs.existsSync(state) ? { storageState: state } : {}) });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('page error', e.message));
  await page.goto('/verixa_prototype.html');
  if (page.url().includes('login')) {
    await page.waitForFunction(() => document.body.classList.contains('ready') && !document.querySelector('.glass')?.inert);
    await page.locator('#email').fill('maya@fernway.test'); await page.locator('#password').fill('Verixa-Demo-2026');
    await page.locator('button.submit').click(); await page.waitForURL('**/verixa_prototype.html**'); await ctx.storageState({ path: state });
  }
  return { browser, ctx, page };
}
const box = async l => { const b = await l.boundingBox(); return b && [b.x, b.y, b.width, b.height].map(Math.round); };
const shot = (page, name) => page.screenshot({ path: path.join(OUT, name + '.png') });
async function webhook(page) {
  const body = JSON.stringify({ action: 'opened', number: 148, pull_request: { number: 148, title: 'Stack coupon codes at checkout', html_url: 'https://github.com/fernway/storefront/pull/148',
    head: { sha: 'c41f7be29d03a6e58b7714f0c2ad91e36b5087fa', ref: 'feature/stack-coupons' }, base: { ref: 'main' }, user: { login: 'lena-ortiz' }, state: 'open', draft: false,
    created_at: new Date().toISOString(), updated_at: new Date().toISOString() }, repository: { full_name: 'fernway/storefront' } });
  const sig = 'sha256=' + crypto.createHmac('sha256', 'demo-video-only-webhook-0123456789').update(body).digest('hex');
  return page.request.post('/webhooks/github', { data: body, headers: { 'content-type': 'application/json', 'x-github-event': 'pull_request', 'x-github-delivery': crypto.randomUUID(), 'x-hub-signature-256': sig } });
}
module.exports = { open, box, shot, webhook, OUT, APP, URL, chromium };
