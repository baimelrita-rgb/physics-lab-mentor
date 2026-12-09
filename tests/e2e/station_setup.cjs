// The students set the station up and the teacher approves it (decision, Dec 2026): the tablet's checklist,
// a reading that does not match, the teacher's card with approve or send back, then the workbench.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/station_setup.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;
(async () => {
  const br = await chromium.launch();
  const tc = await br.newContext({ viewport: { width: 1366, height: 1000 }, deviceScaleFactor: 1 });
  const t = await tc.newPage(); t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true,
    modules: { station_check: true, safety_briefing: false } } })).json();
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p; p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצת הכנה');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-setup');
  const fid = p.url().split('/flow/')[1];
  const items = await p.locator('.wb-setup li').count();
  if (items < 3) throw new Error('setup items: ' + items);
  const inputs = p.locator('.wb-setup-in input');
  for (let i = 0; i < items; i++) {
    const want = (await p.locator('.wb-setup li').nth(i).innerText()).match(/צריך להראות: (?:≈ )?(-?[\d.]+)/)[1];
    await inputs.nth(i).fill(i === 1 ? String(Number(want) + 300) : want);
  }
  await p.screenshot({ path: D + '/1-tablet-setup.png' });
  await p.getByRole('button', { name: 'העמדה מוכנה, שולחים למורה' }).click();
  await p.waitForSelector('text=העמדה נשלחה לאישור המורה');
  await p.screenshot({ path: D + '/2-tablet-sent.png' });
  await t.goto(B + '/teacher/' + live.lesson.id); await sleep(1500);
  await t.getByText('קבוצת הכנה').first().click(); await t.waitForSelector('.t-station');
  if (!(await t.locator('.t-station tr.warn').count())) throw new Error('no mismatch row on the card');
  await t.locator('.t-station').scrollIntoViewIfNeeded();
  await t.screenshot({ path: D + '/3-teacher-card.png' });
  await t.getByRole('button', { name: 'בדקתי בעמדה, אישור' }).click(); await sleep(800);
  await p.waitForSelector('.wb-steps', { timeout: 8000 });
  await p.screenshot({ path: D + '/4-tablet-approved.png' });
  const st = await (await t.request.get(B + '/api/teacher/flows/' + fid)).json();
  if (!st.station || st.station.state !== 'approved') throw new Error('not approved: ' + JSON.stringify(st.station));
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
