// The printable prep sheet of an inquiry exercise (docs/23, stage 10, package D): from the prep wizard's preview of
// EXP-R01 the teacher opens "דף הכנה למורה"; the page has the phases, the key and the hints.
// Usage (a server with teacher rita): node tests/e2e/prepsheet.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium } = require('playwright');
const B = process.argv[2], D = process.argv[3];
let page = null;

(async () => {
  const br = await chromium.launch();
  const ctx = await br.newContext({ viewport: { width: 900, height: 1200 }, deviceScaleFactor: 1 });
  const t = await ctx.newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const r = await t.request.get(B + '/api/teacher/prep/EXP-R01/sheet?level=G10');
  if (!r.ok()) throw new Error('sheet: ' + r.status());
  await t.goto(B + '/api/teacher/prep/EXP-R01/sheet?level=G10');
  const txt = await t.locator('body').innerText();
  for (const s of ['מה קורה בכל שלב', 'למורה בלבד', 'הרמזים, לפי הסדר', 'היכולות שנבחנות']) if (!txt.includes(s)) throw new Error('missing: ' + s);
  await t.screenshot({ path: D + '/1-inquiry-sheet.png', fullPage: true });
  await t.emulateMedia({ media: 'print' });
  await t.screenshot({ path: D + '/2-inquiry-sheet-print.png' });
  console.log('errors:', t.errs.length ? t.errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
