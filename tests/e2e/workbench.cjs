// Walk of an inquiry exercise on the workbench (docs/23, stage 5): join, every phase, a refused window, the
// acceptance card, the verdict, conclusion and transfer. Usage (a server with FLOW_SPEED=3 and teacher rita):
//   node tests/e2e/workbench.cjs http://127.0.0.1:8611 <screenshots dir> ["<playwright device>"]
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3], DEV = process.argv[4] || 'iPad Pro 11 landscape';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;
(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext()).newPage();
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, safety_briefing: false } })).json();
  const ctx = await br.newContext({ ...devices[DEV], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצה ט');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  await p.screenshot({ path: D + '/1-task.png' });
  for (const n of ['תדר בפועל', 'זרם מנוע', 'דרגת עומס', 'מהירות ציר']) await p.getByRole('button', { name: n, exact: true }).click();
  await p.fill('.wb-field textarea', 'נשווה את התדר ואת דרגת העומס כדי לדעת מה גרם לשינוי בזרם');
  await p.getByRole('button', { name: 'התחילו את הניסוי' }).click();
  const now = async () => Number((await p.locator('.wb-run').innerText()).match(/שנייה (\d+)/)[1]);
  const pick = async (t1) => {
    const g = p.locator('.wb-graph-stack svg').last();       // a graph that is on screen, whatever the panel heights
    await g.scrollIntoViewIfNeeded();
    const box = await g.boundingBox();
    const n = await now(); const xmax = Math.max(30, Math.ceil((n + 8) / 10) * 10);
    const fx = (6 + (t1 / xmax) * 688) / 700;
    await p.mouse.click(box.x + fx * box.width, box.y + box.height / 2);
  };
  while (await now() < 14) await sleep(400);
  await p.screenshot({ path: D + '/2-baseline-live.png' });
  await p.getByRole('button', { name: /^רמז · נשארו/ }).click(); await sleep(500);
  if (!(await p.getByRole('button', { name: /הרמז הבא בעוד/ }).count())) throw new Error('no hint gap');
  await p.fill('.wb-ask-in', 'מה זה חלון יציב?'); await p.getByRole('button', { name: 'שאלו', exact: true }).click(); await sleep(600);
  if (!(await p.locator('.wb-chat').count())) throw new Error('no chat');
  await p.screenshot({ path: D + '/2b-hint-ask.png' });
  await pick(13); await sleep(200);
  await p.getByRole('button', { name: /שמרו מדידה/ }).first().click(); await sleep(700);
  await p.fill('.wb-step-panel textarea', 'אם דרגת העומס תעלה, אנחנו מצפים שהזרם יעלה והתדר יישאר');
  await p.getByRole('button', { name: 'שמרו תחזית' }).click(); await sleep(500);
  const t0 = await now();
  while (await now() < t0 + 5) await sleep(300);
  await pick(await now()); await sleep(200);
  await p.getByRole('button', { name: /שמרו מדידה/ }).first().click(); await sleep(800);
  await p.screenshot({ path: D + '/3-refused.png' });
  for (let k = 0; k < 15 && !(await p.locator('.wb-hyp').count()); k++) {   // like a group: try, read the reason, wait, try again
    await sleep(1000); await pick(await now()); await sleep(200);
    await p.getByRole('button', { name: /שמרו מדידה/ }).first().click(); await sleep(600);
  }
  const tas = p.locator('.wb-hyp textarea');
  await tas.nth(0).fill('דרגת העומס עלתה'); await tas.nth(1).fill('ביומן נראה שינוי של דרגת העומס, והתדר בפועל יישאר');
  await tas.nth(2).fill('התדר ירד'); await tas.nth(3).fill('בגרף התדר בפועל נראה ירידה');
  await p.locator('.wb-radio input').first().check();
  await p.screenshot({ path: D + '/4-hypotheses.png' });
  await p.getByRole('button', { name: 'שמרו את ההסברים' }).click(); await sleep(800);
  await p.getByRole('button', { name: 'L1', exact: true }).click();
  await p.getByRole('button', { name: 'תדר בפועל', exact: true }).click();
  await p.locator('.wb-fs select').selectOption({ label: 'זרם מנוע' });
  await p.locator('.wb-fs input[type=number]').last().fill('0.05');
  await p.locator('.wb-fs textarea').fill('אם הזרם יישאר גבוה גם אחרי החזרת העומס');
  await p.screenshot({ path: D + '/5-plan.png' });
  await p.getByRole('button', { name: 'הציגו כרטיס קבלה' }).click(); await sleep(800);
  await p.screenshot({ path: D + '/6-card.png' });
  await p.getByRole('button', { name: 'אשרו בדיקה' }).click(); await sleep(500);
  const t1 = await now();
  while (await now() < t1 + 10) await sleep(300);
  for (let k = 0; k < 15 && !(await p.getByRole('button', { name: 'שמרו מסקנה' }).count()); k++) {
    await pick(await now()); await sleep(200);
    await p.getByRole('button', { name: /שמרו מדידה/ }).first().click(); await sleep(800);
    if (!(await p.getByRole('button', { name: 'שמרו מסקנה' }).count())) await sleep(1000);
  }
  await p.screenshot({ path: D + '/7-verdict.png' });
  await p.fill('.wb-step-panel textarea', 'בתדר 35 הרץ הזרם עלה מ־0.73 אמפר ל־0.94 אמפר כשדרגת העומס עלתה, וכשהחזרנו את העומס הוא חזר ל־0.73 אמפר');
  for (const n of ['בסיס', 'אחרי השינוי', 'אימות']) await p.locator('.wb-step-panel .s2-cite', { hasText: n }).click();
  await p.getByRole('button', { name: 'שמרו מסקנה' }).click(); await sleep(700);
  await p.fill('.wb-step-panel textarea', 'נשנה רק דבר אחד בכל פעם ונשאיר את השני קבוע, ונשווה חלונות יציבים לבסיס');
  await p.getByRole('button', { name: 'שלחו תשובה' }).click(); await sleep(700);
  await p.screenshot({ path: D + '/8-done.png' });
  // REQ-C-04: the end screen shows the prediction again; REQ-M-05: back to a saved moment from the table, then release
  if (!(await p.locator('.wb-ended').innerText()).includes('התחזית שכתבתם')) throw new Error('no prediction on the end screen');
  const back = p.locator('.wb-table .wb-back').first();
  const end = Number((await back.innerText()).match(/(\d+)\D*$/)[1]);     // "8–13 ↩": the window ends at second 13
  await back.click(); await sleep(400);
  const frozenText = await p.getByRole('button', { name: /חזרה לזמן אמת/ }).innerText();
  if (!frozenText.includes(`מוקפא בשנייה ${end})`)) throw new Error('table row did not freeze at its moment: ' + frozenText);
  await p.screenshot({ path: D + '/9-back-to-moment.png' });
  await p.getByRole('button', { name: /חזרה לזמן אמת/ }).click(); await sleep(300);
  if (!(await p.getByRole('button', { name: /הקפאת התצוגה/ }).count())) throw new Error('release did not return to live');
  console.log('errors:', errs.length ? errs : 'none', 'ended:', await p.locator('.wb-ended h2').innerText().catch(() => 'NO'));
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
