// Misconceptions of an inquiry group (docs/23, stage 10, package D): a group on EXP-R01 that leads with "the
// frequency command changed" shows that misconception on its card in the teacher's live lesson; its leading
// explanation goes to the projector for the class discussion, without the group's name.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/misconceptions.cjs http://127.0.0.1:8611 <screenshots dir>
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
  const t = await (await br.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 })).newPage();
  t.errs = []; t.on('pageerror', (e) => t.errs.push(String(e)));
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const p = await join(br, t, 'EXP-R01', 'קבוצת פקודה');
  await p.act('task', { signals: ['output_frequency', 'shaft_speed', 'shaft_torque'], reason: 'נשווה תדר, מהירות ומומנט' });
  await p.windowNow();
  await p.act('predict', { text: 'המהירות תשתנה' });
  await p.windowNow();
  await p.act('hypotheses', { items: [{ text: 'ביקשו מהווסת תדר אחר', expect: 'פקודת התדר תשתנה' }, { text: 'העומס עלה', expect: 'המומנט יעלה' }], leading: 0 });
  const lid = (await (await t.request.get(B + '/api/teacher/lessons')).json()).slice(-1)[0].id;
  await t.goto(B + '/teacher/' + lid);
  const card = t.locator('.t-card', { hasText: 'קבוצת פקודה' }).first();
  await card.locator('.st-mchip').first().waitFor();
  const chip = await card.locator('.st-mchip').first().innerText();
  if (!chip.includes('פקודת תדר')) throw new Error('not the expected misconception: ' + chip);
  await card.screenshot({ path: D + '/1-card-misconception.png' });
  // the class discussion: the group's leading explanation on the projector, without its name
  await card.getByRole('button', { name: 'פתח יומן' }).click();
  await t.locator('.t-disc-row', { hasText: 'ההסבר המוביל' }).getByRole('button', { name: 'לדיון בכיתה' }).click();
  await t.waitForSelector('text=נשלח למקרן ✓');
  await t.locator('.t-drawer').screenshot({ path: D + '/2-drawer-discussion.png' });
  // the assessment assistant for the group: a suggestion by the group's own abilities, no name of the class
  await t.locator('.t-drawer .ap').getByRole('button', { name: 'הצגת הערכה' }).click();
  await t.locator('.t-drawer .ap .ap-line').first().waitFor();
  const ap = await t.locator('.t-drawer .ap').innerText();
  if (!ap.includes('?')) throw new Error('no question to ask in the assessment: ' + ap);
  await t.locator('.t-drawer .ap').screenshot({ path: D + '/2b-drawer-assist.png' });
  await t.locator('.t-drawer .x.big').click();
  await t.getByRole('button', { name: 'מצב מקרן' }).click();
  await t.getByRole('button', { name: /^דיון/ }).click();
  await t.waitForSelector('.proj-snap');
  const proj = await t.locator('body').innerText();
  if (proj.includes('קבוצת פקודה')) throw new Error('the group name is on the projector');
  if (!proj.includes('ביקשו מהווסת תדר אחר')) throw new Error('the explanation is not on the projector');
  await t.screenshot({ path: D + '/3-projector.png' });
  const errs = [...t.errs, ...p.errs];
  console.log('errors:', errs.length ? errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
