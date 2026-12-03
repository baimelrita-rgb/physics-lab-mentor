// The characterization archetype on the workbench (docs/23, stage 9c): EXP-1b. The shape is chosen before
// the series, the series plan (values, what stays constant, what is measured), the acceptance card, one
// stable window per value with the X–Y graph growing, and the fitted line once the series is judged.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/series.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 })).newPage();
  const errs = [];
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1b', setup_ack: true, safety_briefing: false } })).json();
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  p.on('pageerror', (e) => errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצה ע');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  const fid = p.url().split('/flow/')[1];
  const act = async (a, body) => (await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} })).json();
  const view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  const windowNow = async () => {
    const before = (await view()).records.windows.length;
    for (let k = 0; k < 60; k++) {
      const v = await view();
      if (v.now >= 6 && v.stable && v.stable.stable) {
        await act('capture', { t0: Math.floor(v.now) - 5, t1: Math.floor(v.now) });
        if ((await view()).records.windows.length > before) return;
      }
      await sleep(400);
    }
    throw new Error('no stable window');
  };

  await act('task', { signals: ['frequency_command', 'shaft_speed', 'load_command'], reason: 'נשנה רק את התדר ונמדוד את מהירות הציר' });
  await windowNow();
  await p.reload(); await p.waitForSelector('.wb-shapes');
  await p.getByRole('button', { name: 'עולה בקו ישר' }).click();
  await p.fill('textarea[aria-label="התחזית במילים"]', 'כשהתדר גדל השדה מסתובב מהר יותר, ולכן גם הציר');
  await p.screenshot({ path: D + '/1-shape-prediction.png' });
  await p.getByRole('button', { name: 'שמרו תחזית' }).click(); await sleep(800);
  // the series plan
  await p.waitForSelector('input[aria-label="ערך 1"]');
  await p.fill('input[aria-label="ערך 1"]', '30'); await p.fill('input[aria-label="ערך 2"]', '40');
  await p.getByRole('button', { name: 'הציגו כרטיס קבלה' }).click(); await sleep(600);   // two values only: refused
  if (!(await p.locator('.s2-alert.warn').count())) throw new Error('a series of two values was not refused');
  await p.fill('input[aria-label="ערך 3"]', '50');
  await p.getByRole('button', { name: /^(✓ )?דרגת עומס$/ }).click();
  await p.getByRole('button', { name: /^(✓ )?מהירות ציר$/ }).click();
  await p.locator('.wb-fs textarea').nth(0).fill('נבדוק אם הנקודות מסתדרות בקו ישר');
  await p.locator('.wb-fs textarea').nth(1).fill('אם הנקודות יתעקמו או שהמרווחים ביניהן לא יהיו שווים');
  await p.screenshot({ path: D + '/2-series-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס קבלה' }).click(); await sleep(800);
  await p.screenshot({ path: D + '/3-series-card.png' });
  await p.getByRole('button', { name: 'התחילו את הסדרה' }).click(); await sleep(800);
  await windowNow();
  await p.reload(); await p.waitForSelector('.wb-xy');
  await p.locator('.wb-xy').scrollIntoViewIfNeeded(); await p.screenshot({ path: D + '/4-series-midway.png' });
  await windowNow(); await windowNow();
  await p.reload(); await p.waitForSelector('.wb-xy-fit');
  await p.screenshot({ path: D + '/5-series-done.png' });
  await p.locator('.wb-xy').scrollIntoViewIfNeeded(); await p.locator('.wb-xy').screenshot({ path: D + '/6-xy-graph.png' });
  const v = await view();
  if (v.phase !== 'conclude' || v.records.verdict.verdict !== 'matches') throw new Error('series not judged: ' + v.phase);
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
