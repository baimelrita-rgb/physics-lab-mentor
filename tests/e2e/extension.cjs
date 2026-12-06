// The numeric extension question on the skeleton (plan L10; docs/23, stage 10, package D): after the group ends
// EXP-R01, the tablet shows the question; a wrong number gets "try again", a right one "correct", never the answer.
// Usage (a server with FLOW_SPEED=3 and teacher rita): node tests/e2e/extension.cjs http://127.0.0.1:8611 <screenshots dir>
const { chromium, devices } = require('playwright');
const B = process.argv[2], D = process.argv[3];
let page = null;

(async () => {
  const br = await chromium.launch();
  const t = await (await br.newContext()).newPage();
  await t.request.post(B + '/api/auth/login', { data: { username: 'rita', password: 'demo-password' } });
  const live = await (await t.request.post(B + '/api/teacher/lessons', { data: { exercise_id: 'EXP-R01', setup_ack: true } })).json();
  const p = await (await br.newContext({ ...devices['iPad Pro 11 landscape'], deviceScaleFactor: 1 })).newPage(); page = p;
  p.errs = []; p.on('pageerror', (e) => p.errs.push(String(e)));
  const fid = (await (await p.request.post(B + '/api/join', { data: { code: live.lesson.code, label: 'קבוצת חישוב' } })).json()).id;
  const r = await p.request.post(`${B}/api/flows/${fid}/end_open`, { data: { missing: 'עוד מדידה של המומנט' } });
  if (!r.ok()) throw new Error('end_open: ' + r.status());
  await p.goto(B + '/flow/' + fid);
  const box = p.locator('.wb-ext');
  await box.waitFor();
  await box.locator('input').fill('5');
  await box.getByRole('button', { name: 'בדקו' }).click();
  await box.locator('text=נסו שוב').waitFor();
  await box.screenshot({ path: D + '/1-extension-wrong.png' });
  await box.locator('input').fill('2,2');
  await box.getByRole('button', { name: 'בדקו' }).click();
  await box.locator('text=נכון!').waitFor();
  if (await box.locator('input').count()) throw new Error('the input is still there after a right answer');
  await p.screenshot({ path: D + '/2-extension-right.png' });
  console.log('errors:', p.errs.length ? p.errs : 'none', 'ok');
  await br.close();
})().catch(async (e) => { console.error('FAIL', e.message); if (page) await page.screenshot({ path: D + '/FAIL.png' }).catch(() => {}); process.exit(1); });
