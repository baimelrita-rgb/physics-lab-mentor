// The archetypes of a fault on the workbench (docs/23, stage 9): EXP-3 (the teacher starts the event; a row
// after the stop is questioned; the moment before is found with the event log and the stepper; the
// independent source at the same conductor and moment, after a prediction) and EXP-4 (the recheck panel).
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/faults.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

async function join(br, code, label) {
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  await p.goto(B + '/join?code=' + code);
  await p.fill('#label', label);
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  const fid = p.url().split('/flow/')[1];
  const act = async (a, body) => (await p.request.post(`${B}/api/flows/${fid}/${a}`, { data: body || {} })).json();
  const view = async () => (await p.request.get(`${B}/api/flows/${fid}`)).json();
  return { p, fid, act, view };
}

async function toChange({ act, view }) {
  await act('task', { signals: ['line_current', 'drive_state', 'output_frequency'], reason: 'נשווה כל מוליך לפני ובזמן השינוי' });
  for (let k = 0; k < 40; k++) {
    const v = await view();
    if (v.now >= 9) { const r = await act('capture', { t0: Math.floor(v.now) - 5, t1: Math.floor(v.now) }); if (r.phase || r.view) break; }
    await sleep(400);
  }
  await act('predict', { text: 'שלושת הזרמים יישארו קרובים זה לזה' });
}

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 })).newPage();
  const errs = [];
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });

  // ---------------------------------------------------------------- EXP-3
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-3', setup_ack: true, safety_briefing: false } })).json();
  const g = await join(br, live.lesson.code, 'קבוצה מ');
  g.p.on('pageerror', (e) => errs.push(String(e)));
  await toChange(g);
  // the teacher's live screen shows "waiting for the event" with a button
  await t.goto(B + '/teacher/' + live.lesson.id);
  await t.waitForSelector('.t-alert');
  await t.screenshot({ path: D + '/1-teacher-trigger.png' });
  await t.getByRole('button', { name: 'הפעלת האירוע' }).click(); await sleep(2500);
  const p = g.p;
  await p.waitForSelector('.wb-log li');
  // a tap on the graph well after the stop: refused with the question about the drive's state
  const g0 = p.locator('.wb-graph-stack svg').last(); await g0.scrollIntoViewIfNeeded();
  const box = await g0.boundingBox();
  await p.mouse.click(box.x + box.width * 0.97, box.y + box.height / 2); await sleep(300);
  await p.getByRole('button', { name: /שמרו שורה/ }).first().click(); await sleep(800);
  if (!(await p.locator('.s2-alert.warn').count())) throw new Error('a row after the stop was not refused');
  await p.screenshot({ path: D + '/2-after-stop-refused.png' });
  // the event log puts the moment at the change; the stepper moves two tenths on
  await p.locator('.wb-log li button').first().click(); await sleep(200);
  for (let k = 0; k < 2; k++) { await p.getByRole('button', { name: /שנייה קדימה/ }).click(); await sleep(150); }
  await p.screenshot({ path: D + '/3-moment-before-stop.png' });
  await p.getByRole('button', { name: /שמרו שורה/ }).first().click(); await sleep(900);
  if (!(await p.locator('.wb-hyp').count())) throw new Error('the row before the stop was not saved');
  const tas = p.locator('.wb-hyp textarea');
  await tas.nth(0).fill('באחד המוליכים כמעט לא עבר זרם'); await tas.nth(1).fill('גם המודד העצמאי יראה קרוב לאפס באותו רגע');
  await tas.nth(2).fill('החיישן התקלקל'); await tas.nth(3).fill('המודד העצמאי יראה זרם רגיל');
  await p.locator('.wb-radio input').first().check();
  await p.getByRole('button', { name: 'שמרו את ההסברים' }).click(); await sleep(900);
  // the plan with the independent source: conductor, moment, prediction
  await p.getByRole('button', { name: /זרם קו U$/ }).click();
  await p.fill('.wb-fs textarea[aria-label="התחזית במילים"]', 'אם באמת לא עבר זרם, גם המודד יראה קרוב לאפס');
  await p.getByRole('button', { name: 'כמו הקריאה בעמדה ברגע הזה' }).click();
  await p.locator('.wb-fs input[type=number]').fill('0.05');
  await p.locator('.wb-fs textarea').last().fill('אם המודד יראה זרם רגיל, נחזור לבדוק את ערוץ המדידה');
  await p.getByRole('button', { name: 'הציגו כרטיס בדיקה' }).click(); await sleep(800);
  await p.screenshot({ path: D + '/4-mismatch.png' });
  if (!(await p.locator('.s2-alert.warn').count())) throw new Error('another conductor was not questioned');
  await p.getByRole('button', { name: /זרם קו V$/ }).click();
  await p.getByRole('button', { name: 'הציגו כרטיס בדיקה' }).click(); await sleep(800);
  await p.screenshot({ path: D + '/5-card.png' });
  await p.getByRole('button', { name: 'חשפו את הקריאה' }).click(); await sleep(900);
  if (!(await p.locator('caption', { hasText: 'קריאות מהמקור העצמאי' }).count())) throw new Error('no reveal row');
  await p.screenshot({ path: D + '/6-revealed.png', fullPage: true });

  // ---------------------------------------------------------------- EXP-4: the recheck panel
  const live4 = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-4', setup_ack: true, safety_briefing: false } })).json();
  const h = await join(br, live4.lesson.code, 'קבוצה נ');
  h.p.on('pageerror', (e) => errs.push(String(e)));
  await toChange(h);
  let v = await h.view();
  for (let k = 0; k < 40 && v.phase === 'change'; k++) { await sleep(500); v = await h.view(); await h.act('capture', { t: v.now }); v = await h.view(); }
  await h.act('hypotheses', { items: [{ text: 'החיישן התקלקל', expect: 'המודד יראה זרם רגיל' }, { text: 'הזרם באמת עלה', expect: 'גם המודד יראה עלייה' }], leading: 0 });
  v = await h.view();
  const mt = v.records.moments.filter((m) => m.role === 'change')[0].t;
  await h.act('plan', { action: 'reveal_source:clamp_meter', instance: 'V', t: mt, change_mind: 'אם גם המודד יראה עלייה',
                        prediction: { text: 'המודד יישאר קרוב לבסיס', expect: 'baseline', half_width: 0.1 } });
  await h.act('confirm', {});
  await sleep(2500);
  await h.p.reload(); await h.p.waitForSelector('.wb-steps');
  await h.p.screenshot({ path: D + '/7-exp4-recheck.png', fullPage: true });
  if (!(await h.p.getByRole('heading', { name: 'בדיקה חוזרת במקור העצמאי' }).count())) throw new Error('no recheck panel');
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
