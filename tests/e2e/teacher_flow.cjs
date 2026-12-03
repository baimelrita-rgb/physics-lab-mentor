// The teacher and an inquiry lesson (docs/23, stage 8): prep wizard pages, the live card, the drawer with the
// timeline and the abilities, stop and explain on the tablet, and the CSV.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/teacher_flow.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;
(async () => {
  const br = await chromium.launch();
  const tctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const t = await tctx.newPage(); page = t;
  const errs = []; t.on('pageerror', (e) => errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });

  // prep: the wizard reaches the inquiry preview and the settings
  await t.goto(B + '/teacher/prep');
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.locator('.picker-item', { hasText: 'ניסוי חקר' }).first().click();
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.waitForSelector('.pv-phases');
  await t.screenshot({ path: D + '/1-prep-preview.png' });
  await t.getByRole('button', { name: 'הבא' }).click();
  await t.getByRole('button', { name: 'פי 2' }).click();
  await t.screenshot({ path: D + '/2-prep-settings.png' });

  // a lesson and a group that works a little: a refused window, then the correction, then a raised hand
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, safety_briefing: false } })).json();
  const sctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const g = await sctx.newPage();
  await g.goto(B + '/join?code=' + live.lesson.code);
  await g.fill('#label', 'קבוצה ט');
  await g.getByRole('button', { name: 'הצטרפו' }).click();
  await g.waitForURL(/\/flow\//);
  const fid = g.url().split('/flow/')[1];
  const act = async (a, body) => (await g.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} })).json();
  const now = async () => (await (await g.request.get(`${B}/api/flows/${fid}`)).json()).now;
  await act('task', { signals: ['output_frequency', 'line_current', 'load_command', 'shaft_speed'], reason: 'נשווה תדר ועומס' });
  while (await now() < 12) await sleep(300);
  await act('capture', { t0: 6, t1: 11 });
  await act('predict', { text: 'אם העומס יעלה הזרם יעלה' });
  await sleep(2500);
  let n = await now(); await act('capture', { t0: n - 5, t1: n });          // refused: during the change
  for (let k = 0; k < 30; k++) {
    await sleep(700); n = await now();
    const v = await act('capture', { t0: n - 5, t1: n });
    if (v.phase === 'hypothesize') break;
  }
  await act('hand', { raised: true, reason: 'לא ברור מה לכתוב בהסבר' });

  // the live screen
  await t.goto(B + '/teacher/' + live.lesson.id);
  await t.waitForSelector('.t-flow-dots');
  await sleep(1200);
  await t.screenshot({ path: D + '/3-live.png' });
  await t.locator('.t-hand button', { hasText: 'טיפלתי' }).click(); await sleep(800);
  if (await t.locator('.t-hand').count()) throw new Error('hand still raised');

  // stop and explain: the tablet shows the teacher's message and the run waits
  await t.getByRole('button', { name: 'עצרו והסבירו' }).first().click(); await sleep(1500);
  await g.screenshot({ path: D + '/4-tablet-paused.png' });
  if (!(await g.locator('.wb-from').count())) throw new Error('no teacher message on the tablet');
  await t.getByRole('button', { name: 'המשך', exact: true }).first().click(); await sleep(800);

  // the drawer: timeline with the early mark and the correction, abilities
  await t.getByRole('button', { name: 'פתח יומן' }).first().click();
  await t.waitForSelector('.t-tl li');
  if (!(await t.locator('.t-tl li.m-early').count()) || !(await t.locator('.t-tl li.m-correction').count())) throw new Error('no early mark or correction');
  await t.screenshot({ path: D + '/5-drawer.png' });
  await t.getByRole('button', { name: 'ניסיונות ותיקונים' }).click(); await sleep(300);
  await t.locator('.t-drawer').evaluate((el) => el.scrollTo(0, 0));
  await t.locator('.t-abil .t-sc').nth(2).click();
  await t.getByRole('button', { name: 'אישור הציון' }).click(); await sleep(800);
  await t.screenshot({ path: D + '/6-drawer-abilities.png' });
  await t.locator('.t-drawer .x').click();
  const csv = await (await t.request.get(`${B}/api/teacher/lessons/${live.lesson.id}/export.csv?by=group`)).text();
  if (!csv.includes('מדידות תקפות') || !csv.includes('קבוצה ט')) throw new Error('csv');
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
