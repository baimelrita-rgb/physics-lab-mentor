// The teacher's additional test scenario (docs/23, stage 9; requirement document 1): a group whose test did not
// confirm its prediction turns to the teacher, the teacher opens another scenario from the group's journal, and
// the tablet goes back to planning a test while the run shows the new conditions. EXP-1 (a simulation: the
// frequency rises to 45 Hz) through the screens; EXP-R01 (a recorded continuation) through the API.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/scenarios.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

async function group(br, t, xid, label) {
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: xid, setup_ack: true, safety_briefing: false } })).json();
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', label);
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  const fid = p.url().split('/flow/')[1];
  p.lesson = live.lesson; p.fid = fid;
  p.act = async (a, body) => {
    const r = await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} });
    const j = await r.json();
    if (!r.ok()) throw new Error(a + ': ' + JSON.stringify(j));
    return j;
  };
  p.view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  p.windowNow = async () => {
    const before = (await p.view()).records.windows.length;
    for (let k = 0; k < 120; k++) {
      const v = await p.view();
      if (v.now >= 6 && v.stable && v.stable.stable) {
        await p.request.post(`${B}/api/flows/${fid}/capture`, { data: { t0: Math.floor(v.now) - 5, t1: Math.floor(v.now) } });
        if ((await p.view()).records.windows.length > before) return;
      }
      await sleep(400);
    }
    throw new Error('no stable window');
  };
  return p;
}

(async () => {
  const br = await chromium.launch();
  const tctx = await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 });
  const t = await tctx.newPage();
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });

  // ---- EXP-1: a test that does not undo the cause, then the teacher's scenario
  const p = await group(br, t, 'EXP-1', 'קבוצת תרחיש');
  await p.act('task', { signals: ['output_frequency', 'line_current', 'load_command'], reason: 'נשווה את הזרם לתדר ולעומס' });
  await p.windowNow();
  await p.act('predict', { text: 'הזרם ישתנה' });
  await p.windowNow();
  await p.act('hypotheses', { items: [{ text: 'העומס עלה', expect: 'הזרם יעלה' }, { text: 'התדר ירד', expect: 'התדר בפועל ירד' }], leading: 1 });
  await p.act('plan', { action: 'set_control:frequency', value: 35, hold: ['load_command'],
    prediction: { role: 'line_current', expect: 'baseline', half_width: 0.03 }, change_mind: 'אם הזרם לא יחזור' });
  await p.act('confirm', {});
  await p.windowNow();
  let v = await p.view();
  if (v.phase !== 'verify' || v.records.verdict.verdict === 'matches') throw new Error('EXP-1 first test: ' + v.phase + ' ' + v.records.verdict?.verdict);
  await p.act('hand', { reason: 'בדקנו את התדר והזרם לא חזר' });

  await t.goto(B + '/teacher/' + p.lesson.id);
  await t.getByRole('button', { name: 'פתח יומן' }).first().click();
  await t.waitForSelector('text=תרחיש בדיקה נוסף'); await sleep(400);
  await t.locator('.t-scen').scrollIntoViewIfNeeded();
  await t.screenshot({ path: D + '/1-teacher-scenario.png' });
  await t.getByRole('button', { name: /^פתיחה: אותה בדיקה בתדר 45 הרץ/ }).click(); await sleep(900);
  if (!(await t.locator('.t-scen button[disabled]').count())) throw new Error('the scenario button is still enabled');
  await t.locator('.t-drawer').evaluate((el) => el.scrollTo(0, el.scrollHeight)); await sleep(300);
  await t.screenshot({ path: D + '/2-teacher-timeline.png' });

  v = await p.view();
  if (v.phase !== 'test') throw new Error('after the scenario: ' + v.phase);
  for (let k = 0; k < 60 && (await p.view()).now < v.now + 12; k++) await sleep(400);
  await p.reload(); await p.waitForSelector('text=תרחיש בדיקה נוסף'); await sleep(800);
  await p.screenshot({ path: D + '/3-tablet-new-scenario.png' });
  await p.act('plan', { action: 'set_control:load', value: 'L1', hold: ['output_frequency'],
    prediction: { role: 'line_current', expect: 'baseline', half_width: 0.03 }, change_mind: 'אם הזרם לא יחזור' });
  await p.act('confirm', {});
  await p.windowNow();
  v = await p.view();
  if (!['verify', 'conclude'].includes(v.phase)) throw new Error('EXP-1 second test: ' + v.phase);
  await p.reload(); await p.waitForSelector('.wb-steps'); await sleep(800);
  await p.screenshot({ path: D + '/4-tablet-second-test.png' });

  // ---- EXP-R01: the recorded continuation, through the API
  const r = await group(br, t, 'EXP-R01', 'קבוצת הקלטה');
  await r.act('task', { signals: ['output_frequency', 'shaft_speed', 'shaft_torque'], reason: 'נשווה תדר, מהירות ומומנט' });
  await r.windowNow();
  await r.act('predict', { text: 'המהירות תשתנה' });
  await r.windowNow();
  await r.act('hypotheses', { items: [{ text: 'העומס עלה', expect: 'המומנט יעלה' }, { text: 'התדר ירד', expect: 'התדר ירד' }], leading: 0 });
  const res = await t.request.post(`${B}/api/teacher/flows/${r.fid}/act/scenario`, { data: { scenario: 'X-SECOND-RUN' } });
  if (!res.ok()) throw new Error('R01 scenario: ' + (await res.text()));
  const d = await res.json();
  if (!d.timeline.some((x) => x.text.includes('הרצה מוקלטת נוספת'))) throw new Error('R01: no timeline line');
  const errs = [...t.errs, ...p.errs, ...r.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
