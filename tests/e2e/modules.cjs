// The lesson modules (docs/23, stage 10; docs/21 section 15): the prep wizard's "what is on in the lesson" step,
// with defaults by the exercise's source and the level and the locked modules, a lesson opened from it with the
// free question and the raised hand turned off, and a group's tablet without them.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/modules.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });

  await t.goto(B + '/teacher/prep');
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.locator('.picker-item', { hasText: 'ניסוי ראשון · הזרם במנוע' }).first().click();
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.waitForSelector('.pv-phases');
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.locator('label', { hasText: 'עברתי על ההגדרה והבטיחות' }).locator('input').check();
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.waitForSelector('text=מה פעיל בשיעור');
  const box = (title) => t.locator('label.prep-mod', { hasText: title }).locator('input');
  if (await box('תדריך בטיחות בטאבלט').isChecked()) throw new Error('safety briefing is on by default in a simulation');
  if (!(await box('רווחה, בטיחות ושפה פוגענית').isDisabled())) throw new Error('wellbeing can be turned off');
  await box('שאלה פתוחה למנטור').uncheck();
  await box('כפתור "צריכים את המורה"').uncheck();
  await sleep(300);
  await t.screenshot({ path: D + '/1-prep-modules.png', fullPage: true });
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.waitForSelector('text=רמז בלבד');
  await t.getByRole('button', { name: 'פתיחת השיעור עכשיו' }).click();
  await t.waitForURL(/\/teacher\/[0-9a-f]{20,}/);
  const lid = t.url().split('/teacher/')[1];
  const live = await (await t.request.get(B + '/api/teacher/lessons/' + lid)).json();

  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצת מודולים');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps'); await sleep(800);
  if (await p.locator('.wb-ask-in').count()) throw new Error('the free question is shown');
  if (await p.locator('.hand-btn').count()) throw new Error('the raised hand is shown');
  if (!(await p.locator('.problem-btn').count())) throw new Error('"a problem at the station" is missing');
  await p.screenshot({ path: D + '/2-tablet-modules.png' });
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
