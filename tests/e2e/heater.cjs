// Genericity test 3 in the browser (docs/23, stage 9 package e): a second station, ST-HEATER, with no line of
// code of its own. The teacher builds a heater proposal in the generator tab (and drops it), then a group works
// the heater exercise of the library (made by the generator) on the tablet: signals, baseline, the change, a
// test with the fan picked by its name, and the verdict.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/heater.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

(async () => {
  const br = await chromium.launch();
  const tctx = await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 });
  const t = await tctx.newPage(); page = t;
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });

  // ---- the generator tab: a heater proposal, checked, then dropped
  await t.goto(B + '/teacher/content?view=inquiry');
  await t.waitForSelector('text=צרו הצעה');
  const sel = (l) => t.locator('label', { hasText: new RegExp('^' + l) }).locator('select');
  await sel('סוג ניסוי').selectOption({ value: 'A-INTERVENE' });
  await sel('עמדה').selectOption({ value: 'ST-HEATER' });
  await sel('מה ישתנה בתרחיש').selectOption({ value: 'power' });
  await t.getByRole('button', { name: 'צרו הצעה' }).click();
  await t.waitForSelector('text=הוספה לספרייה (כטיוטה)', { timeout: 60000 }); await sleep(500);
  await t.screenshot({ path: D + '/1-generator-heater.png', fullPage: true });
  const props = await (await t.request.get(B + '/api/teacher/generator2/proposals')).json();
  const heater = props.filter((p) => p.exercise.station === 'ST-HEATER');
  if (!heater.length || !heater[0].report.every((r) => r.ok)) throw new Error('heater proposal: ' + JSON.stringify(heater[0]?.report));
  for (const p of heater) await t.request.delete(B + '/api/teacher/generator2/' + p.id);

  // ---- a lesson on the library's heater exercise
  const lib = await (await t.request.get(B + '/api/teacher/exercises')).json();
  const xid = lib.find((x) => x.station === 'ST-HEATER' || (x.id || '').startsWith('EXG-'))?.id;
  if (!xid) throw new Error('no heater exercise in the library');
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: xid, setup_ack: true, safety_briefing: false } })).json();
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצת חימום');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  const fid = p.url().split('/flow/')[1];
  const act = async (a, body) => {
    const r = await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} });
    if (!r.ok()) throw new Error(a + ': ' + (await r.text()));
    return r.json();
  };
  const view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  const windowNow = async () => {
    const before = (await view()).records.windows.length;
    for (let k = 0; k < 120; k++) {
      const v = await view();
      if (v.now >= 6 && v.stable && v.stable.stable) {
        await p.request.post(`${B}/api/flows/${fid}/capture`, { data: { t0: Math.floor(v.now) - 5, t1: Math.floor(v.now) } });
        if ((await view()).records.windows.length > before) return;
      }
      await sleep(400);
    }
    throw new Error('no stable window');
  };
  for (const n of ['טמפרטורת הלוח', 'הספק בגוף החימום', 'מצב המאוורר']) await p.getByRole('button', { name: n, exact: true }).click();
  await p.fill('.wb-field textarea', 'נשווה את הטמפרטורה להספק כדי לדעת אם הלוח מקבל יותר חום');
  await p.screenshot({ path: D + '/2-heater-task.png' });
  await p.getByRole('button', { name: 'התחילו את הניסוי' }).click(); await sleep(600);
  await windowNow();
  await act('predict', { text: 'אם משהו ישתנה, נראה את זה בטמפרטורת הלוח' });
  await windowNow();
  let v = await view();
  if (v.phase !== 'hypothesize') throw new Error('heater: ' + v.phase);
  await act('hypotheses', { items: [{ text: 'המאוורר כבר לא מקרר', expect: 'ההספק יישאר כמו בבסיס' },
    { text: 'ההספק לגוף החימום עלה', expect: 'הזרם וההספק יעלו' }], leading: 0 });
  await p.reload(); await p.waitForSelector('text=הציגו כרטיס קבלה'); await sleep(800);
  await p.screenshot({ path: D + '/3-heater-graphs.png' });
  await p.getByRole('radio', { name: 'שינוי המאוורר' }).check();
  await p.getByRole('button', { name: 'פועל', exact: true }).click();
  await p.getByRole('button', { name: 'הספק בגוף החימום', exact: true }).click();
  await p.locator('.wb-fs select').selectOption({ label: 'טמפרטורת הלוח' });
  await p.locator('.wb-fs input[type=number]').last().fill('1.5');
  await p.locator('.wb-fs textarea').fill('אם הטמפרטורה תישאר גבוהה גם כשהמאוורר פועל');
  await p.screenshot({ path: D + '/4-heater-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס קבלה' }).click(); await sleep(800);
  await p.screenshot({ path: D + '/5-heater-card.png' });
  await p.getByRole('button', { name: 'אשרו בדיקה' }).click(); await sleep(600);
  await windowNow();
  await p.reload(); await p.waitForSelector('text=מדידת האימות תואמת את התחזית'); await sleep(800);
  v = await view();
  if (v.phase !== 'conclude' || v.records.verdict.verdict !== 'matches') throw new Error('heater verdict: ' + v.phase + ' ' + v.records.verdict?.verdict);
  await p.screenshot({ path: D + '/6-heater-verdict.png' });
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
