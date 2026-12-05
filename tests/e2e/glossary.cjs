// The glossary by level on the tablet (docs/20, docs/23 stage 10): in a ט׳ lesson a term is marked in the
// mentor's words and opens the young definition; "what is" a term taught later gets the note "you will learn it later".
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/glossary.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext()).newPage();
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-1', setup_ack: true, level: 'G9' } })).json();
  const ctx = await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 });
  const p = await ctx.newPage(); page = p;
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  await p.goto(B + '/join?code=' + live.lesson.code);
  await p.fill('#label', 'קבוצת מילון');
  if (await p.locator('.join-members button').count()) await p.locator('.join-members button').first().click();
  await p.getByRole('button', { name: 'הצטרפו' }).click();
  await p.waitForURL(/\/flow\//); await p.waitForSelector('.wb-steps');
  await p.fill('.wb-ask-in', 'מה זה מומנט?');
  await p.getByRole('button', { name: 'שאלו' }).click(); await sleep(800);
  const term = p.locator('.wb-mentor .term-b', { hasText: 'מומנט' }).first();
  await term.click(); await sleep(300);
  const pop = await p.locator('.term-pop').innerText();
  if (!pop.includes('כמה חזק')) throw new Error('not the young definition: ' + pop);
  await p.screenshot({ path: D + '/1-term-g9.png' });
  await p.fill('.wb-ask-in', 'מה זה מהירות סינכרונית?');
  await p.getByRole('button', { name: 'שאלו' }).click(); await sleep(800);
  const said = await p.locator('.wb-mentor .s2-bubble').innerText();
  if (!said.includes('זה מושג שתלמדו בהמשך')) throw new Error('no "later" note: ' + said);
  if (await p.locator('.wb-mentor .term-b', { hasText: 'מהירות סינכרונית' }).count()) throw new Error('an untaught term is marked');
  await p.screenshot({ path: D + '/2-term-later.png' });
  console.log('errors:', p.errs.length ? p.errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
