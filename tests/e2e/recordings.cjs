// The recording exercises on the workbench (docs/23, stage 9 package d): EXP-R01 tests by an action that joins
// a recorded continuation (a branch), EXP-R04 compares a recorded run with the nameplate, EXP-R05 compares two
// recorded runs, EXP-R02 and EXP-R03 check the data record (missing, measured earlier) before and after a
// prediction. The tablet offers only the values that have a recorded branch.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/recordings.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

async function join(br, t, xid, label) {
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
  p.act = async (a, body) => {
    const r = await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} });
    const j = await r.json();
    if (!r.ok()) throw new Error(a + ': ' + JSON.stringify(j));
    return j;
  };
  p.view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  p.windowNow = async () => {
    const before = (await p.view()).records.windows.length;
    for (let k = 0; k < 100; k++) {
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
  const t = await (await br.newContext()).newPage();
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const errs = [];

  // ---- EXP-R01: a recorded branch
  let p = await join(br, t, 'EXP-R01', 'קבוצה נ');
  await p.act('task', { signals: ['output_frequency', 'shaft_speed', 'shaft_torque'], reason: 'נשווה תדר, מהירות ומומנט' });
  await p.windowNow();
  await p.act('predict', { text: 'המהירות תשתנה' });
  await p.windowNow();
  await p.act('hypotheses', { items: [{ text: 'העומס עלה', expect: 'המומנט יעלה' }, { text: 'התדר ירד', expect: 'התדר בפועל ירד' }], leading: 0 });
  await p.reload(); await p.waitForSelector('text=הציגו כרטיס קבלה');
  const offered = await p.locator('.wb-fs button').allInnerTexts();
  if (offered.includes('L2') || offered.includes('L0')) throw new Error('a value without a branch was offered: ' + offered.join('|'));
  await p.screenshot({ path: D + '/1-branch-plan.png' });
  await p.act('plan', { action: 'set_control:load', value: 'L1', hold: ['output_frequency'],
    prediction: { role: 'shaft_speed', expect: 'baseline', half_width: 8 }, change_mind: 'אם המהירות לא תחזור' });
  await p.reload(); await p.waitForSelector('text=אשרו בדיקה');
  await p.screenshot({ path: D + '/2-branch-card.png' });
  await p.getByRole('button', { name: 'אשרו בדיקה' }).click(); await sleep(800);
  await p.windowNow();
  await p.reload(); await p.waitForSelector('.wb-steps'); await sleep(800);
  let v = await p.view();
  if (v.phase !== 'conclude' || v.records.verdict.verdict !== 'matches') throw new Error('R01: ' + v.phase + ' ' + v.records.verdict?.verdict);
  await p.screenshot({ path: D + '/3-branch-verdict.png' });
  errs.push(...p.errs);

  // ---- EXP-R04: a recorded run against the nameplate
  p = await join(br, t, 'EXP-R04', 'קבוצה ס');
  await p.act('task', { signals: ['shaft_torque', 'shaft_speed', 'line_current'], reason: 'נשווה את המומנט ואת המהירות ללוחית' });
  await p.windowNow();
  await p.act('predict', { text: 'המומנט יעלה' });
  await p.windowNow();
  for (const [role, entry, expect] of [['shaft_torque', 'rated_torque', 'above'], ['shaft_speed', 'rated_speed', 'near']]) {
    await p.act('plan', { action: 'reveal_source:nameplate', row: 'change', role, entry, prediction: { expect, text: 'לפי המדידה' }, change_mind: 'אם היחס ייצא אחר' });
    await p.act('confirm', {});
  }
  await p.reload(); await p.waitForSelector('.wb-table'); await sleep(500);
  v = await p.view();
  if (v.phase !== 'conclude' || v.records.references.length !== 2) throw new Error('R04: ' + v.phase);
  await p.locator('.wb-table').last().evaluate((e) => e.scrollIntoView({ block: 'start' })); await sleep(300);
  await p.screenshot({ path: D + '/4-recording-reference.png' });
  errs.push(...p.errs);

  // ---- EXP-R05: two recorded runs
  p = await join(br, t, 'EXP-R05', 'קבוצה ע');
  await p.act('task', { signals: ['shaft_speed', 'output_frequency', 'shaft_torque', 'line_current'], reason: 'נשווה את אותם גדלים בשתי ההרצות' });
  await p.windowNow();
  await p.act('predict', { text: 'משהו ישתנה בהרצה ב׳' });
  await p.act('plan', { action: 'compare_runs:B', change_mind: 'אם גודל ישתנה בכיוון אחר',
    prediction: { directions: { shaft_speed: 'up', output_frequency: 'up', shaft_torque: 'same', line_current: 'same' }, text: 'המהירות תעלה' } });
  await p.act('confirm', {});
  await p.windowNow();
  await p.reload(); await p.waitForSelector('.wb-table'); await sleep(500);
  v = await p.view();
  if (v.phase !== 'conclude' || v.records.verdict.verdict !== 'matches') throw new Error('R05: ' + v.phase + ' ' + v.records.verdict?.verdict);
  await p.screenshot({ path: D + '/5-recording-runs.png' });
  await p.locator('.wb-table').last().evaluate((e) => e.scrollIntoView({ block: 'start' })); await sleep(300);
  await p.screenshot({ path: D + '/6-recording-runs-table.png' });
  errs.push(...p.errs);
  // ---- EXP-R02: the data record of an empty channel, through the tablet's form
  p = await join(br, t, 'EXP-R02', 'קבוצה פ');
  await p.act('task', { signals: ['line_current', 'shaft_speed'], reason: 'נשווה את שלושת הזרמים לאורך ההרצה' });
  await p.windowNow();
  await p.act('predict', { text: 'נחפש שינוי באחד הזרמים' });
  for (let k = 0; k < 60 && (await p.view()).now < 14; k++) await sleep(400);
  await p.act('capture', { t: 14 });
  await p.act('hypotheses', { items: [{ text: 'חסרים נתונים בערוץ V', expect: 'הרשומה תראה שלא נמדד ערך' },
    { text: 'לא עבר זרם במוליך V', expect: 'הזרם במוליכים האחרים ישתנה' }], leading: 0 });
  await p.reload(); await p.waitForSelector('text=באיזה ערוץ הקריאה נראתה לכם חשודה');
  await p.getByRole('button', { name: /^(✓ )?זרם קו V$/ }).click();
  await p.getByRole('button', { name: /^(✓ )?אין ערך ברשומה$/ }).click();
  await p.locator('.wb-fs textarea').nth(0).fill('אם רק המדידה לא הגיעה, הרשומה תראה שאין ערך');
  await p.locator('.wb-fs textarea').nth(1).fill('אם הרשומה תראה ערך שנמדד באותו רגע');
  await p.screenshot({ path: D + '/7-record-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס בדיקה' }).click(); await sleep(700);
  await p.screenshot({ path: D + '/8-record-card.png' });
  await p.getByRole('button', { name: 'חשפו את הרשומה' }).click(); await sleep(900);
  for (let k = 0; k < 30 && (await p.view()).now < 17; k++) await sleep(400);
  await p.act('capture', { t: Math.floor((await p.view()).now) });
  await p.reload(); await p.waitForSelector('text=בדיקה חוזרת ברשומת הנתונים');
  const rc = p.locator('.wb-step-panel', { hasText: 'בדיקה חוזרת ברשומת הנתונים' });
  await rc.locator('.s2-cite').first().click();
  await rc.locator('textarea').fill('הערוץ עדיין ריק, והזרמים האחרים כמו בבסיס');
  await rc.getByRole('button', { name: /^(✓ )?אין ערך ברשומה$/ }).click();
  await p.screenshot({ path: D + '/9-record-recheck.png' });
  await rc.getByRole('button', { name: 'חשפו את הרשומה' }).click(); await sleep(900);
  v = await p.view();
  if (v.phase !== 'conclude' || v.records.reveals.length !== 2) throw new Error('R02: ' + v.phase + ' ' + v.records.reveals.length);
  await p.locator('.wb-table').last().evaluate((e) => e.scrollIntoView({ block: 'start' })); await sleep(300);
  await p.screenshot({ path: D + '/10-record-table.png' });
  errs.push(...p.errs);

  // ---- EXP-R03: how old the speed reading was
  p = await join(br, t, 'EXP-R03', 'קבוצה צ');
  await p.act('task', { signals: ['output_frequency', 'shaft_speed'], reason: 'נשווה את התדר ואת המהירות' });
  await p.windowNow();
  await p.act('predict', { text: 'נחפש שינוי בתדר או במהירות' });
  for (let k = 0; k < 60 && (await p.view()).now < 15; k++) await sleep(400);
  await p.act('capture', { t: 15 });
  await p.act('hypotheses', { items: [{ text: 'הקריאה של המהירות לא מהרגע הזה', expect: 'הרשומה תראה שנמדדה קודם' },
    { text: 'העומס עצר את המנוע', expect: 'המומנט יעלה' }], leading: 1 });
  await p.act('plan', { action: 'reveal_source:data_record', channel: 'speed_rpm', t: 15,
    prediction: { expect: 'ok', text: 'המנוע באמת נשאר איטי' }, change_mind: 'אם הרשומה תראה שהערך ישן' });
  await p.act('confirm', {});
  await p.reload(); await p.waitForSelector('.wb-verdict, .wb-table'); await sleep(500);
  v = await p.view();
  if (v.records.verdict.verdict !== 'not_yet') throw new Error('R03: ' + v.records.verdict.verdict);
  await p.screenshot({ path: D + '/11-record-stale-finding.png' });
  errs.push(...p.errs);
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
