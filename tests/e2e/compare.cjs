// The reference and the runs archetypes on the workbench (docs/23, stage 9c part 2): EXP-5 (the motor's
// nameplate) and EXP-6 (two runs). A wrong reference is refused, two quantities are compared with the
// nameplate, directions are predicted before run B, and the two runs are compared side by side.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/compare.cjs http://127.0.0.1:8611 <screenshots dir>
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
  p.act = async (a, body) => (await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} })).json();
  p.view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  p.windowNow = async () => {
    const before = (await p.view()).records.windows.length;
    for (let k = 0; k < 80; k++) {
      const v = await p.view();
      if (v.now >= 6 && v.stable && v.stable.stable) {
        await p.act('capture', { t0: Math.floor(v.now) - 5, t1: Math.floor(v.now) });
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

  // ---- EXP-5: the nameplate
  let p = await join(br, t, 'EXP-5', 'קבוצה ל');
  await p.act('task', { signals: ['shaft_torque', 'shaft_speed', 'line_current'], reason: 'נשווה את המומנט ואת המהירות ללוחית' });
  await p.windowNow();
  await p.act('predict', { text: 'המומנט יעלה' });
  await p.windowNow();
  await p.reload(); await p.waitForSelector('text=איזו שורה מהלוחית');
  await p.getByRole('button', { name: /^(✓ )?מומנט N·m/ }).click();
  await p.getByRole('button', { name: /^(✓ )?מהירות נקובה/ }).click();
  await p.getByRole('button', { name: /^(✓ )?מעל הערך הנקוב/ }).click();
  await p.locator('.wb-fs textarea').nth(1).fill('אם היחס יהיה רחוק מ־100%');
  await p.getByRole('button', { name: 'הציגו כרטיס השוואה' }).click(); await sleep(700);
  if (!(await p.locator('.s2-alert.warn').count())) throw new Error('a reference of another quantity was not refused');
  await p.screenshot({ path: D + '/1-wrong-reference.png' });
  await p.getByRole('button', { name: /^(✓ )?מומנט נקוב/ }).click();
  await p.screenshot({ path: D + '/2-reference-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס השוואה' }).click(); await sleep(700);
  await p.screenshot({ path: D + '/3-reference-card.png' });
  await p.getByRole('button', { name: 'חשפו את הערך הנקוב' }).click(); await sleep(900);
  await p.screenshot({ path: D + '/4-first-comparison.png' });
  await p.getByRole('button', { name: /^(✓ )?מהירות ציר rpm/ }).click();
  await p.getByRole('button', { name: /^(✓ )?מהירות נקובה/ }).click();
  await p.getByRole('button', { name: /^(✓ )?קרוב לערך הנקוב/ }).click();
  await p.locator('.wb-fs textarea').nth(1).fill('אם המהירות תהיה רחוקה מהנקובה');
  await p.getByRole('button', { name: 'הציגו כרטיס השוואה' }).click(); await sleep(700);
  await p.getByRole('button', { name: 'חשפו את הערך הנקוב' }).click(); await sleep(900);
  let v = await p.view();
  if (v.phase !== 'conclude' || v.records.references.length !== 2) throw new Error('reference: ' + v.phase);
  await p.locator('.wb-table').last().scrollIntoViewIfNeeded();
  await p.locator('.wb-table').last().evaluate((e) => e.scrollIntoView({ block: 'start' })); await sleep(300);
  await p.screenshot({ path: D + '/5-reference-table.png' });
  await p.locator('.wb-panel').screenshot({ path: D + '/6-reference-conclude.png' });
  const e1 = p.errs;

  // ---- EXP-6: two runs
  p = await join(br, t, 'EXP-6', 'קבוצה מ');
  await p.act('task', { signals: ['shaft_speed', 'output_frequency', 'shaft_torque', 'line_current'], reason: 'נשווה את אותם גדלים בשתי ההרצות' });
  await p.windowNow();
  await p.act('predict', { text: 'משהו ישתנה בהרצה ב׳' });
  await p.reload(); await p.waitForSelector('.wb-dir-row');
  const row = (n) => p.locator('.wb-dir-row', { hasText: n });
  await row('מהירות ציר').getByRole('button', { name: /עלייה/ }).click();
  await row('זרם מנוע').getByRole('button', { name: /עלייה/ }).click();
  await row('מומנט').getByRole('button', { name: /בלי שינוי/ }).click();
  await p.locator('.wb-fs textarea').nth(1).fill('אם גודל ישתנה בכיוון אחר ממה שחזינו');
  await p.screenshot({ path: D + '/7-runs-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס קבלה' }).click(); await sleep(700);
  await p.screenshot({ path: D + '/8-runs-card.png' });
  await p.getByRole('button', { name: 'התחילו את הרצה ב׳' }).click(); await sleep(900);
  await p.windowNow();
  await p.reload(); await p.waitForSelector('.wb-table');
  v = await p.view();
  if (v.phase !== 'conclude' || v.records.verdict.verdict !== 'not_yet') throw new Error('runs: ' + v.phase + ' ' + v.records.verdict?.verdict);
  await p.locator('.wb-table').last().evaluate((e) => e.scrollIntoView({ block: 'start' })); await sleep(300);
  await p.screenshot({ path: D + '/9-runs-compared.png' });
  await p.locator('.wb-panel').screenshot({ path: D + '/10-runs-verdict.png' });
  console.log('errors:', [...e1, ...p.errs].length ? [...e1, ...p.errs] : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
