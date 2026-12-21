// node render.cjs [t1 t2 ...]  -> stills at those seconds in build/check; without times: every frame to build/frames
const { chromium } = require('./lib.cjs'); const fs = require('fs'), path = require('path');
const FPS = 30, times = process.argv.slice(2).map(Number), WORKERS = 3;
(async () => {
  const b = await chromium.launch(); const dir = path.join(__dirname, times.length ? 'build/check' : 'build/frames');
  fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
  const open = async () => { const p = await b.newPage({ viewport: { width: 1920, height: 1080 } }); p.on('pageerror', e => console.log('error', e.message));
    await p.goto('file:///' + path.join(__dirname, 'film.html').replace(/\\/g, '/')); await p.evaluate(() => Promise.all([window.ready, ...[...document.images].map(i => i.decode())])); return p; };
  const snap = async (p, t, f) => { await p.evaluate(t => window.seek(t), t); await p.screenshot({ path: path.join(dir, f), type: 'jpeg', quality: 95 }); };
  if (times.length) { const p = await open(); for (const t of times) await snap(p, t, String(Math.round(t * 10)).padStart(5, '0') + '.jpg'); }
  else {
    const total = Math.round(await (await open()).evaluate(() => window.TOTAL) * FPS), per = Math.ceil(total / WORKERS), t0 = Date.now(); let done = 0;
    await Promise.all(Array.from({ length: WORKERS }, async (_, w) => { const p = await open();
      for (let i = w * per; i < Math.min(total, (w + 1) * per); i++) { await snap(p, i / FPS, String(i).padStart(5, '0') + '.jpg'); if (++done % 600 === 0) console.log(done + '/' + total, Math.round((Date.now() - t0) / 1000) + 's'); } }));
    console.log('frames', total);
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
