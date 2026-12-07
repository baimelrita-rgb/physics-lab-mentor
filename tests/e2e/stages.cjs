// Time in each phase of an inquiry group in the class report (docs/23, stage 10, package D): a group works a few
// phases of EXP-1; the class report's "where they get stuck" lists the inquiry phases with their median time.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/stages.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const CLASS = 'י׳ שלבים ' + Date.now() % 10000;
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, class_name: CLASS } })).json();
  const fid = (await (await t.request.post(B + '/api/join', { data: { code: live.lesson.code, label: 'קבוצת זמן' } })).json()).id;
  await t.request.post(`${B}/api/flows/${fid}/task`, { data: { signals: ['output_frequency', 'shaft_speed', 'shaft_torque'], reason: 'נשווה תדר ומהירות' } });
  await t.request.post(`${B}/api/flows/${fid}/hint`, { data: {} });
  await new Promise((r) => setTimeout(r, 1500));
  await t.request.post(`${B}/api/flows/${fid}/end_open`, { data: { missing: 'עוד מדידה של המומנט' } });
  await t.goto(B + '/teacher/class?class=' + encodeURIComponent(CLASS));
  const sec = t.locator('section', { hasText: 'איפה נתקעים' });
  await sec.locator('.cv-stage').first().waitFor();
  const txt = await sec.innerText();
  if (!txt.includes('רמז')) throw new Error('no hint on a phase: ' + txt);
  await sec.screenshot({ path: D + '/1-class-stages.png' });
  console.log('errors:', t.errs.length ? t.errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
