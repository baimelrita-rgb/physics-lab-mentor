// Abilities in the reports and the personal summary (docs/23, stage 10, package C): the same two students run
// two inquiry exercises; the teacher confirms the abilities of both. The tablet's summary of the second puts the
// ability they reached for the first time first, and the class and student reports show the abilities.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/abilities.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
let page = null;
const CLASS = 'י׳ יכולות ' + Date.now() % 10000;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const ids = (await (await t.request.post(B + '/api/teacher/roster', { data: { class_name: CLASS, names: ['שירה', 'תומר'] } })).json()).students.map((s) => s.id);
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));

  let fid = null;
  for (const scores of [[1, 1, 1, 1], [2, 1, 1, 0]]) {
    const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, class_name: CLASS, level: 'G10' } })).json();
    const j = await (await p.request.post(B + '/api/join', { data: { code: live.lesson.code, label: 'קבוצת שירה', members: ids } })).json();
    fid = j.id;
    const r = await p.request.post(B + `/api/flows/${fid}/end_open`, { data: { missing: 'עוד מדידה של הזרם' } });
    if (!r.ok()) throw new Error('end_open: ' + r.status() + ' ' + await r.text());
    const det = await (await t.request.get(B + '/api/teacher/flows/' + fid)).json();
    const sc = Object.fromEntries(det.abilities.map((a, i) => [a.id, scores[i]]));
    const c = await t.request.post(B + `/api/teacher/flows/${fid}/act/abilities`, { data: { scores: sc } });
    if (!c.ok()) throw new Error('confirm: ' + c.status() + ' ' + await c.text());
  }

  await p.goto(B + '/flow/' + fid);
  await p.waitForSelector('.wb-summary');
  const sum = await p.locator('.wb-summary').innerText();
  if (!sum.includes('חדש:') || !sum.includes('בפעם הראשונה')) throw new Error('no new behavior: ' + sum);
  await p.screenshot({ path: D + '/1-tablet-summary.png' });

  await t.goto(B + '/teacher/class?class=' + encodeURIComponent(CLASS));
  await t.waitForSelector('.cv-abil');
  if (!(await t.locator('.cv-abil').innerText()).includes('שירה')) throw new Error('no student row in the abilities table');
  await t.locator('.cv-abil').screenshot({ path: D + '/2-class-abilities.png' });

  await t.goto(B + '/teacher/students?class=' + encodeURIComponent(CLASS));
  await t.locator('tr', { hasText: 'שירה' }).first().click();
  await t.waitForSelector('text=ניסויי חקר (2)');
  await t.screenshot({ path: D + '/3-student-abilities.png', fullPage: true });
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
