// Drives the real app through the whole loop and saves stills (2x PNG), live sequences (JPEG + times) and click positions.
const { open, box, shot, webhook, OUT, APP, URL } = require('./lib.cjs');
const fs = require('fs'), path = require('path');
const meta = { points: {}, seqs: {} };
const save = () => fs.writeFileSync(path.join(OUT, 'meta.json'), JSON.stringify(meta, null, 1));
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  for (const x of fs.readdirSync(OUT, { recursive: false })) fs.rmSync(path.join(OUT, x), { recursive: true });
  fs.rmSync(path.join(__dirname, 'build/state.json'), { force: true });
  const { browser, page } = await open();
  const at = async (name, l) => { meta.points[name] = await box(l); save(); };
  const rail = n => page.locator('.rail').getByRole('button', { name: n });
  const park = () => page.mouse.move(900, 805);
  const still = async (name, ms = 900) => { await park(); await wait(ms); await shot(page, name); console.log('still', name); };
  const cdp = await page.context().newCDPSession(page);
  const record = async (name, until, max = 60000, tail = 1500) => {   // Chrome's own screencast, with the time of each frame
    const dir = path.join(OUT, name); fs.mkdirSync(dir, { recursive: true });
    const times = []; let t0 = null;
    const on = e => { t0 ??= e.metadata.timestamp; fs.writeFileSync(path.join(dir, String(times.length).padStart(4, '0') + '.jpg'), Buffer.from(e.data, 'base64'));
      times.push(Math.round((e.metadata.timestamp - t0) * 1000)); cdp.send('Page.screencastFrameAck', { sessionId: e.sessionId }).catch(() => {}); };
    cdp.on('Page.screencastFrame', on);
    await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 94, maxWidth: 2880, maxHeight: 1620, everyNthFrame: name === 'run-live' ? 8 : 1 });
    const end = Date.now() + max; while (Date.now() < end && !await until().catch(() => false)) await wait(700);
    await wait(tail); await cdp.send('Page.stopScreencast'); cdp.off('Page.screencastFrame', on);
    meta.seqs[name] = times; save(); console.log('seq', name, times.length, 'frames', times.at(-1), 'ms');
  };

  // 1 connected workspace
  await rail('Integrations').click(); await still('connect', 1800);
  await at('toLibrary', rail('Test Library'));
  // 2 library
  await rail('Test Library').click(); await still('library-empty', 1500);
  const dir = path.join(APP, 'staging/startup/tests');
  const specs = fs.readdirSync(path.join(dir, 'playwright')).filter(n => n.endsWith('.spec.ts'));
  await page.locator('input[type=file]').first().setInputFiles(specs.map(n => path.join(dir, 'playwright', n)));
  await still('library-checked', 2500);
  const confirm = page.getByRole('button', { name: /Confirm import/ }); await at('confirm', confirm);
  const r = await page.request.post('/api/library/apply', { data: { specs: specs.map(name => ({ name, text: fs.readFileSync(path.join(dir, 'playwright', name), 'utf-8') })),
    collection: { name: 'fernway.postman_collection.json', text: fs.readFileSync(path.join(dir, 'postman/fernway.postman_collection.json'), 'utf-8') } }, headers: { Origin: URL } });
  console.log('library', r.status(), r.ok() ? '' : await r.text());
  await page.reload(); await rail('Test Library').click(); await still('library-saved', 2000);
  // 3 pull requests, then the new one arrives
  await at('toRisk', rail('Risk Analysis')); await rail('Risk Analysis').click();
  await page.getByRole('tab', { name: 'Pull Requests', exact: true }).click(); await still('prs', 2500);
  console.log('webhook', (await webhook(page)).status());
  const item = async () => (await (await page.request.get('/api/analysis/pull-requests')).json()).items?.find(i => i.pr_number === 148);
  await record('pr-live', async () => (await item())?.state === 'scored', 90000, 2500);
  const hero = await item(); console.log(JSON.stringify(hero).slice(0, 900));
  await still('prs-scored', 1500);
  await page.locator('.live-run button:visible, button[aria-label*="ismiss"]:visible, button[aria-label*="lose"]:visible').first().click({ timeout: 4000 }).catch(() => console.log('no close button'));
  const row = page.getByRole('tabpanel', { name: 'Pull Requests' }).locator('tr.risk-row').filter({ hasText: '#148' }); await at('heroRow', row);
  if ((await row.getAttribute('aria-expanded')) !== 'true') await row.click();
  await still('pr-open', 1500); 
  const inner = y => row.evaluate((e, y) => { let p = e.parentElement; while (p && !(p.scrollHeight > p.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(p).overflowY))) p = p.parentElement; p.scrollTo(0, y); }, y);
  await inner(330); await still('pr-open2', 900); await inner(5000); await still('pr-open3', 900); await inner(0);
  // 4 graph, live log, overview
  await page.evaluate(() => scrollTo(0, 0));
  await page.getByRole('tab', { name: 'Dependency graph', exact: true }).click(); await wait(1500); await page.locator('select.rg-select:visible').first().selectOption({ label: await page.locator('select.rg-select:visible').first().locator('option').filter({ hasText: '#148' }).first().textContent() }); await still('graph', 4500);
  await page.getByRole('tab', { name: 'Live runs and logs', exact: true }).click(); await still('log', 5000); await page.mouse.move(400, 780); await page.mouse.wheel(0, 420); await still('log2', 1500); await page.evaluate(() => scrollTo(0, 0));
  await page.getByRole('tab', { name: 'Overview', exact: true }).click(); await still('overview', 3000);
  await page.mouse.move(1300, 600); await page.mouse.wheel(0, 900); await still('overview2', 2000); await page.evaluate(() => scrollTo(0, 0));
  // 5 gate 1
  await at('toTests', rail('Test Runs')); await rail('Test Runs').click();
  await page.getByRole('tab', { name: 'Test runs', exact: true }).click(); await still('runs-before', 1500);
  const num = page.getByLabel('Pull request number to test'), run = page.getByRole('button', { name: 'Run Now', exact: true });
  await num.fill('148'); await at('runInput', num); await at('runNow', run); await still('runs-typed', 600);
  await run.click(); await park();
  await record('run-live', async () => (await (await page.request.get('/api/runs?pr_number=148')).json()).items[0]?.state !== 'running', 560000, 2500);
  const done = (await (await page.request.get('/api/runs?pr_number=148')).json()).items[0];
  console.log(done.state, JSON.stringify(done.counts), done.note, '\n' + done.steps.map(s => s.text).join('\n'));
  const tab = n => page.getByRole('tablist', { name: 'Test Runs views' }).getByRole('tab', { name: n });
  await tab('Results and evidence').click(); await still('results', 2000);
  const fail = page.getByRole('tabpanel', { name: 'Results and evidence' }).locator('tr.risk-row.fail').filter({ hasText: 'WELCOME10' }).first();
  await at('failRow', fail); await fail.click(); await wait(1500);
  await fail.evaluate(e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 90)); await still('evidence', 2500); await page.evaluate(() => scrollBy(0, 560)); await still('evidence2', 1500);
  // 6 gate 2
  await page.evaluate(() => scrollTo(0, 0)); await tab('Drafted tests').click(); await wait(1500);
  if (!await page.locator('tr.risk-row:visible').count()) { await page.getByRole('button', { name: 'Draft tests for gaps' }).click(); await wait(9000); }
  await still('drafts', 1500);
  const d = page.getByRole('tabpanel', { name: 'Drafted tests' }).locator('tr.risk-row').first(); await at('draftRow', d); await d.click(); await still('draft-open', 1200);
  const ok = page.getByRole('button', { name: 'Approve and add to library' }).first(); await ok.scrollIntoViewIfNeeded(); await still('draft-open2', 900); await at('draftOk', ok);
  await ok.click(); await still('draft-ok', 1500);
  // 7 gate 3
  await page.evaluate(() => scrollTo(0, 0)); await tab('Tickets').click(); await still('tickets', 2000);
  const tp = page.getByRole('tabpanel', { name: 'Tickets' });
  const t = tp.locator('tr.risk-row').filter({ hasText: 'WELCOME10 takes 10%' }).first(); await at('ticketRow', t); await t.click(); await t.evaluate(e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 90)); await still('ticket-open', 1800);
  const file = tp.getByRole('button', { name: 'Approve and file in Jira' }); await file.scrollIntoViewIfNeeded(); await still('ticket-open2', 900); await at('fileIt', file);
  await file.click(); await wait(2500); await still('ticket-filed', 600);
  await t.evaluate(e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 90)); await still('tickets-filed', 800); await page.evaluate(() => scrollTo(0, 0));
  console.log('jira', JSON.stringify(await (await fetch('http://127.0.0.1:8051/_issues')).json()).slice(0, 1500));
  // 8 the whole loop
  await at('toAgents', rail('Agent Workflow')); await rail('Agent Workflow').click(); await wait(1500);
  await page.locator('select:visible').first().selectOption('148').catch(e => console.log('select', e.message)); await still('workflow', 4000);
  await browser.close(); save();
})().catch(e => { console.error(e); process.exit(1); });
