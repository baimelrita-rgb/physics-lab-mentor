// The demo class (docs/23, stage 10, package D): it now has inquiry lessons too, so a new teacher sees the
// abilities, the inquiry phases ("where they get stuck") and the misconceptions of inquiry groups.
// Usage (a server with teacher rita): node tests/e2e/democlass.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium } = require('playwright');
const B = process.argv[2], D = process.argv[3];
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const r = await (await t.request.post(B + '/api/teacher/demo-class')).json();
  if (!r.inquiry_lessons) throw new Error('no inquiry lessons: ' + JSON.stringify(r));
  await t.goto(B + '/teacher/class?class=' + encodeURIComponent(r.class_name));
  await t.waitForSelector('.cv-abil');
  const sec = t.locator('section', { hasText: 'איפה נתקעים' });
  if (!(await sec.innerText()).includes('(חקר)')) throw new Error('no inquiry phases in the stages');
  await t.screenshot({ path: D + '/1-demo-class.png', fullPage: true });
  console.log('errors:', t.errs.length ? t.errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
