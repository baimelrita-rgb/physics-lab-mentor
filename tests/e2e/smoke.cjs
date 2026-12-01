// Browser smoke test for CI: a teacher opens a lesson, a station joins with the code and works
// through to the recording, the teacher sees the station, and the lesson ends. No page errors.
// Run against a server in demo mode:  BASE=http://127.0.0.1:8000 node tests/e2e/smoke.cjs
const { chromium } = require('playwright');
const BASE = process.env.BASE || 'http://127.0.0.1:8000';

(async () => {
  const b = await chromium.launch();
  const errors = [];
  const page = async (w, h) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h } });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(String(e)));
    return p;
  };
  const t = await page(1440, 1000);
  await t.goto(`${BASE}/teacher`);
  await t.click('button.picker-item:has-text("תרגיל 1 ·")');
  await t.click('.quick-open .primary.big');                  // the quick open asks first (preview, class, draft warning)
  await t.waitForURL(/teacher\/\w{32}$/);
  const code = (await t.textContent('.t-code-n')).trim();
  if (!/^\d{6}$/.test(code)) throw new Error(`bad lesson code ${code}`);

  const s = await page(1180, 820);                       // tablet
  await s.goto(`${BASE}/join?code=${code}`);
  await s.fill('#label', 'קבוצה 1');
  await s.click('.join-box button.primary');
  // New tablet design: safety briefing, background card and question, prediction, then the recording.
  await s.waitForSelector('.s2-title:has-text("בטיחות בעמדה")');
  for (const b of await s.locator('.s2-toggle').all()) await b.click();
  await s.click('.s2-go');
  await s.waitForSelector('text=שאלת הבנה');
  for (let i = 0; i < 5 && await s.locator('.s2-next:enabled').count(); i++) await s.click('.s2-next');
  await s.click('.s2-opt:has-text("1,200")');
  await s.click('.s2-go');
  await s.waitForSelector('.s2-title:has-text("מה לדעתכם יקרה")');
  for (const row of await s.locator('.s2-list .s2-row').all()) await row.locator('.s2-opt').nth(1).click();
  await s.click('.s2-go');
  await s.waitForSelector('text=מה לדעתכם גרם לשינוי', { timeout: 30000 });

  await t.waitForSelector('.t-card:has-text("קבוצה 1")', { timeout: 10000 });
  await t.click('button:has-text("סיום שיעור")');
  await t.click('.s2-modal .primary');                       // the in-app end dialog (round 2, 4.3)
  await t.waitForSelector('text=השיעור הסתיים', { timeout: 10000 });

  await b.close();
  if (errors.length) throw new Error(`page errors: ${errors.join(' | ')}`);
  console.log('smoke ok, lesson', code);
})().catch((e) => { console.error('SMOKE FAILED:', e.message); process.exit(1); });
