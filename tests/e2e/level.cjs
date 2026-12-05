// The class level on the teacher's screens (docs/20 wave B, docs/23 stage 10): the live lesson shows the level and
// the teacher changes it mid-lesson (the group's glossary follows), the class report has the level per lesson and
// the mixed-levels note, and prep preselects the class's last level and shows it in the summary.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/level.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;
const CLASS = 'ט׳ רמות ' + Date.now() % 10000;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  t.on('dialog', (d) => d.accept());
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const first = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, level: 'G10', class_name: CLASS, date: '2026-11-20' } })).json();
  await t.request.post(B + `/api/teacher/lessons/${first.lesson.id}/close_all`);
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, level: 'G9', class_name: CLASS } })).json();

  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצת רמה');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  const fid = p.url().split('/flow/')[1].split(/[?#]/)[0];

  await t.goto(B + '/teacher/' + live.lesson.id);
  await t.waitForSelector('.t-level-sel');
  if ((await t.locator('.t-level-sel').inputValue()) !== 'G9') throw new Error('the live lesson does not show G9');
  await t.locator('.t-lesson').screenshot({ path: D + '/1-live-level.png' });
  await t.locator('.t-level-sel').selectOption('G11-5');
  await sleep(1500);
  if ((await t.locator('.t-level-sel').inputValue()) !== 'G11-5') throw new Error('the level did not change');
  const v = await (await p.request.get(B + '/api/flows/' + fid)).json();
  if (!v.glossary.some((g) => g.term === 'מהירות סינכרונית')) throw new Error('the group did not get the new level\'s glossary');

  await t.goto(B + '/teacher/class?class=' + encodeURIComponent(CLASS));
  await t.waitForSelector('.cv-level');
  const head = await t.locator('.cv-level').innerText();
  if (!head.includes('רמות שונות')) throw new Error('no mixed-levels note: ' + head);
  await t.locator('.cv-level').locator('xpath=..').screenshot({ path: D + '/2-class-levels.png' });

  await t.goto(B + '/teacher/prep');
  await t.locator('.chip-btn', { hasText: CLASS }).first().click();
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.waitForSelector('text=בשיעור הקודם של');
  const sel = await t.locator('.chip-btn.sel').allInnerTexts();
  await sleep(300);
  await t.screenshot({ path: D + '/3-prep-level.png' });
  if (!sel.some((x) => x.includes('י״א'))) throw new Error('prep did not preselect the class level: ' + sel);
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
