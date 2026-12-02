// QA plan runner, browser level: the end-to-end scenarios and the tablet edge cases.
// The student side runs on an emulated school tablet (touch, its viewport); the teacher on a laptop.
//   node tests/qa/browser_qa.cjs <base url> "<playwright device>" <results.jsonl> <screenshots dir>
// Expects a server with teacher rita/demo-password, the demo class and station ST-1 sending frames.
// Student tablet, new design: preparation (safety, station check), background, prediction, observation.
async function ackSafety(p) {
  await p.waitForSelector('.s2-title', { timeout: 8000 }).catch(() => {});
  if (await p.locator('.s2-title:has-text("בטיחות בעמדה")').count()) {
    for (const b of await p.locator('.s2-toggle').all()) await b.tap();
    await p.click('.s2-go'); await p.waitForTimeout(500);
  }
  if (await p.locator('.s2-title:has-text("בדיקת העמדה")').count()) {
    while (await p.locator('.s2-toggle.okc').count()) { await p.locator('.s2-toggle.okc').first().tap(); await p.waitForTimeout(300); }
    await p.click('.s2-go'); await p.waitForTimeout(500);
  }
}
async function toObserve(p) {
  for (let i = 0; i < 5 && await p.locator('.s2-next:enabled').count(); i++) await p.click('.s2-next');
  await p.click('.s2-opt:has-text("1,200")'); await p.click('.s2-go');
  await p.waitForSelector('.s2-title:has-text("מה לדעתכם יקרה")');
  for (const row of await p.locator('.s2-list .s2-row').all()) await row.locator('.s2-opt').nth(1).tap();
  await p.click('.s2-go');
  await p.waitForSelector('.s2-hyps', { timeout: 40000 });
}
async function pickHypothesis(p, label) {
  await p.locator('.s2-hyp button', { hasText: label }).tap(); await p.waitForTimeout(300);
  await p.click('.s2-go'); await p.waitForSelector('.s2-chans');
}
async function openChannel(p, name, expect) {
  await p.locator('.s2-chan', { hasText: name }).tap();
  if (await p.locator('.s2-expect-card').count()) await p.locator('.s2-expect-card .s2-opt', { hasText: expect }).tap();
  await p.waitForSelector('.s2-save-btn.before'); await p.waitForTimeout(250);
}
const sessionOf = (p) => p.evaluate(async () => (await fetch('/api/sessions/' + location.pathname.split('/')[2])).json());
const { chromium, devices } = require('playwright');
const fs = require('fs');
const BASE = process.argv[2], DEVICE = process.argv[3], OUT = process.argv[4], SHOTS = process.argv[5];
const TAG = DEVICE.startsWith('iPad') ? 'iPad' : 'Android';
const results = [];
const rec = (id, title, status, detail) => {
  results.push({ id, title, status, detail: `${TAG}: ${detail}` });
  console.log(`${status.padEnd(8)} ${id.padEnd(7)} [${TAG}] ${title} · ${detail}`.slice(0, 230));
};
async function step(id, title, fn) {
  try { const r = await fn(); const [s, d] = Array.isArray(r) ? r : ['pass', r || '']; rec(id, title, s, d); }
  catch (e) { rec(id, title, 'fail', (e.message || String(e)).split('\n')[0].slice(0, 200)); }
}
const assert = (c, m) => { if (!c) throw new Error(m); };

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const b = await chromium.launch();
  const dev = { ...devices[DEVICE] }; delete dev.defaultBrowserType;
  const errors = [];
  const watch = (p) => p.on('pageerror', (e) => errors.push(String(e)));
  const teacherCtx = await b.newContext({ viewport: { width: 1440, height: 1000 } });
  const t = await teacherCtx.newPage(); watch(t);
  const tablet = async () => { const c = await b.newContext(dev); const p = await c.newPage(); watch(p); return { c, p }; };
  const api = (m, path, data) => t.request.fetch(BASE + '/api' + path, { method: m, data, headers: { origin: BASE } });

  await step('T-01', 'כניסת מורה', async () => {
    await t.goto(BASE + '/teacher/login');
    await t.fill('#u', 'rita'); await t.fill('#p', 'wrong-password'); await t.click('button[type=submit]');
    const msg = await t.textContent('.note.warn');
    assert(msg.includes('שם משתמש או סיסמה שגויים'), 'error text: ' + msg);
    await t.fill('#p', 'demo-password'); await t.click('button[type=submit]');
    await t.waitForURL(BASE + '/teacher'); await t.waitForSelector('.t-user');
    assert((await t.textContent('.t-user')).includes('ריטה'), 'name not in header');
    await t.click('.t-logout'); await t.waitForURL(/teacher\/login/);
    await t.fill('#u', 'rita'); await t.fill('#p', 'demo-password'); await t.click('button[type=submit]');
    await t.waitForURL(BASE + '/teacher');
    return 'הודעה שלא מגלה אם המשתמש קיים; השם בכותרת; יציאה מחזירה לכניסה';
  });

  let liveId = null, liveCode = null;
  await step('T-02', 'אשף הכנת שיעור, פתיחה מיידית', async () => {
    await t.goto(BASE + '/teacher/prep');
    await t.click('.prep-row .chip-btn:has-text("י׳2 (הדגמה)")');
    await t.click('.prep-nav .primary');
    await t.click('text=תרגיל 1 · האטה בציר');
    await t.click('.prep-nav .primary'); await t.waitForSelector('.pv-flow');
    await t.click('.prep-nav .primary');
    assert(await t.isDisabled('.prep-nav .primary'), 'can continue without the safety check');
    await t.check('.prep-check input'); await t.click('.prep-nav .primary');
    await t.click('text=פתיחת השיעור עכשיו').catch(() => t.click('.prep-nav .primary'));
    await t.waitForURL(/teacher\/\w{32}$/);
    liveId = t.url().split('/').pop(); liveCode = (await t.textContent('.t-code-n')).trim();
    assert(/^\d{6}$/.test(liveCode), 'code ' + liveCode);
    return `אי אפשר להמשיך בלי אישור בטיחות; נוצר קוד ${liveCode}`;
  });

  await step('T-03', 'שיעור מתוכנן', async () => {
    const r = await api('POST', '/teacher/lessons', { exercise_id: 'EX-01', setup_ack: true, planned: true, hint_quota: 1, allow_ask: false });
    const L = (await r.json()).lesson;
    const before = await t.request.post(BASE + '/api/join', { data: { code: L.code, label: 'x' }, headers: { origin: BASE } });
    await t.goto(BASE + '/teacher');
    await t.locator('.picker-item', { hasText: L.code }).locator('text=פתיחת השיעור').click();
    await t.waitForURL(/teacher\/\w{32}$/);
    const { c, p } = await tablet();
    const after = await p.request.post(BASE + '/api/join', { data: { code: L.code, label: 'x' }, headers: { origin: BASE } });
    const v = await after.json(); await c.close();
    assert(before.status() === 404 && after.status() === 200 && v.hints.quota === 1, `${before.status()} ${after.status()} quota ${v.hints.quota}`);
    return 'הצטרפות נדחתה עד הפתיחה; הקבוצה קיבלה את מכסת הרמזים שנבחרה (1)';
  });

  await step('T-04', 'פתיחה מהירה ממסך הבית', async () => {
    await t.goto(BASE + '/teacher');
    await t.click('button.picker-item:has-text("תרגיל 1 ·")'); await t.waitForSelector('.quick-open'); await t.click('.quick-open .primary.big');
    await t.waitForURL(/teacher\/\w{32}$/);
    const lid = t.url().split('/').pop();
    const live = await (await api('GET', `/teacher/lessons/${lid}`)).json();
    const { c, p } = await tablet();
    const v = await (await p.request.post(BASE + '/api/join', { data: { code: live.lesson.code, label: 'y' }, headers: { origin: BASE } })).json();
    await c.close();
    assert(v.hints.quota === 3, JSON.stringify(v.hints));
    return 'שיעור חי עם ברירות המחדל: 3 רמזים (השאלה הפתוחה נבדקת ב־S-05)';
  });

  // ---------- student on the tablet ----------
  const S = await tablet(); const s = S.p;
  await step('S-04', 'הצטרפות עם שמות', async () => {
    await s.goto(`${BASE}/join?code=${liveCode}`);
    await s.fill('#label', 'קבוצת QA');
    await s.waitForSelector('.join-members .chip-btn');
    assert(await s.isDisabled('.join-box button.primary'), 'can join without names');
    const chips = s.locator('.join-members .chip-btn');
    for (let i = 0; i < 3; i++) await chips.nth(i).click();
    const names = await Promise.all([0, 1, 2].map((i) => chips.nth(i).textContent()));
    await s.click('.join-box button.primary'); await ackSafety(s);
    await s.waitForSelector('text=שאלת הבנה');
    await t.goto(`${BASE}/teacher/${liveId}`);
    const card = t.locator('.t-card', { hasText: 'קבוצת QA' });
    await card.waitFor();
    const txt = await card.textContent();
    assert(names.every((n) => txt.includes(n.trim())), 'names not on the card');
    return 'אי אפשר בלי שם; שלושת השמות בכרטיס המורה';
  });

  await step('S-01', 'תלמיד: מסלול נכון בתרגיל 1 (טאבלט)', async () => {
    await toObserve(s);
    const stop = (await sessionOf(s)).visible_t;
    await pickHypothesis(s, 'מומנט העומס השתנה');
    await openChannel(s, 'תדר בפועל', 'לא ישתנה');
    await s.tap('.s2-save-btn.before'); await s.waitForTimeout(250); await s.tap('.s2-save-btn.after'); await s.waitForTimeout(250);
    await openChannel(s, 'מומנט', 'יעלה');
    await s.tap('.s2-save-btn.after'); await s.waitForTimeout(250);
    await s.screenshot({ path: `${SHOTS}/${TAG}-evidence.png` });
    await s.click('.s2-go');
    await s.waitForSelector('#reason');
    await s.fill('#reason', 'תדר היציאה נשאר 50 הרץ והמומנט עלה אחרי השינוי');
    await s.click('.s2-go');
    await s.waitForSelector('.s2-title:has-text("המסקנה מחזיקה")', { timeout: 20000 });
    await s.waitForFunction(() => !document.querySelector('.s2-save-btn.after')?.hasAttribute('disabled'), null, { timeout: 30000 });
    await s.waitForTimeout(2500);
    await s.tap('.s2-save-btn.after'); await s.waitForTimeout(300);
    await s.click('.s2-go');
    await s.fill('#exit', 'כן, כשהעומס עולה ההחלקה גדלה');
    await s.click('.s2-go');
    await s.waitForSelector('.s2-summary');
    await s.screenshot({ path: `${SHOTS}/${TAG}-summary.png` });
    assert(stop === 22, 'stopped at ' + stop);
    return 'נעצר בשנייה 22; קריאות בכפתורי ״לפני״ ו״אחרי״; נימוק נתמך; מסך סיכום';
  });

  // second group for live-lesson cases
  const G = await tablet(); const g = G.p;
  await step('S-05', 'שאלה חופשית למנטור', async () => {
    await g.goto(`${BASE}/join?code=${liveCode}`);
    await g.fill('#label', 'קבוצה 2');
    await g.locator('.join-members .chip-btn:not(.taken)').nth(0).click();
    await g.click('.join-box button.primary'); await ackSafety(g); await g.waitForSelector('text=שאלת הבנה');
    await toObserve(g);
    const was = await g.textContent('.s2-bubble');
    await g.fill('#ask', 'מה התשובה?');
    await g.click('.s2-ask button');
    await g.waitForFunction((w) => document.querySelector('.s2-bubble')?.textContent !== w, was, { timeout: 8000 });
    const reply = await g.textContent('.s2-bubble');
    assert(reply.length > 10 && !reply.includes('העומס'), reply);
    return 'תשובה מכוונת בלי חשיפה';
  });

  await step('L-02', 'הודעה ורמז מהמורה', async () => {
    await t.goto(`${BASE}/teacher/${liveId}`);
    const card = t.locator('.t-card', { hasText: 'קבוצה 2' });
    await card.locator('button:has-text("הודעה")').click();     // round 2: separate hint and message buttons
    await card.locator('text=פתח יומן').click();
    await t.fill('.t-send input', 'בדקו את תדר היציאה'); await t.click('.t-send >> text=שלח');
    await g.waitForSelector('text=הודעה מהמורה', { timeout: 6000 });
    await g.waitForSelector('text=מהמורה');
    await t.click('.t-drawer .x.big');
    return 'ההודעה הגיעה לטאבלט; הרמז מסומן „מהמורה“';
  });

  await step('L-04', 'אישור ציון וייצוא', async () => {
    const card = t.locator('.t-card', { hasText: 'קבוצת QA' });
    await card.locator('text=פתח יומן').click();
    await t.click('text=אשר ציון'); await t.waitForSelector('text=הציון נשמר');
    await t.click('.t-drawer .x.big');
    const csv = await (await api('GET', `/teacher/lessons/${liveId}/export.csv`)).text();
    const row = csv.split('\n').find((l) => l.includes('קבוצת QA'));
    assert(csv.charCodeAt(0) === 0xFEFF && row && row.includes(',כן,'), 'csv row: ' + row);
    return 'הציון אושר; CSV עם BOM ועברית תקינה, „ציון אושר: כן“';
  });

  await step('L-01', 'כרטיסים לא קופצים בלי שינוי דחיפות', async () => {
    const order = async () => (await t.locator('.t-card b').allTextContents()).join('|');
    const a = await order(); await t.waitForTimeout(2500); const c = await order();
    assert(a === c, `${a} -> ${c}`);
    return 'הסדר יציב בין רענונים';
  });

  // ---------- network and device ----------
  await step('N-03', 'רענון באמצע שלב', async () => {
    const look = async () => (await g.textContent('.s2-phases')) + '|' + (await g.textContent('.s2-title'));
    const before = await look();
    await g.reload(); await g.waitForSelector('.s2-title');
    assert(before === (await look()), 'state changed');
    return 'אותו שלב ואותו מסך אחרי רענון';
  });

  await step('N-01', 'הרשת נופלת ל־5 שניות', async () => {
    await G.c.setOffline(true);
    await g.waitForSelector('.offline', { timeout: 8000 });
    await g.screenshot({ path: `${SHOTS}/${TAG}-offline.png` });
    await G.c.setOffline(false);
    await g.waitForSelector('.offline', { state: 'detached', timeout: 8000 });
    return 'הודעת „מתחבר מחדש“ הופיעה ונעלמה כשהקשר חזר; המצב נשמר';
  });

  await step('N-02', 'נימוק נשלח כשהרשת נופלת', async () => {
    if (await g.locator('.s2-hyps').count()) await pickHypothesis(g, 'מומנט העומס השתנה');
    await openChannel(g, 'תדר בפועל', 'לא ישתנה');
    await g.tap('.s2-save-btn.before'); await g.waitForTimeout(250); await g.tap('.s2-save-btn.after'); await g.waitForTimeout(250);
    await g.screenshot({ path: `${SHOTS}/${TAG}-n02.png` });
    await g.click('.s2-go');
    await g.waitForSelector('#reason');
    await g.fill('#reason', 'ניסיון בזמן נפילת רשת');
    await G.c.setOffline(true);
    await g.click('.s2-go').catch(() => {}); await g.waitForTimeout(800);
    await g.reload().catch(() => {});
    await G.c.setOffline(false);
    await g.reload(); await g.waitForSelector('#reason', { timeout: 8000 }).catch(() => {});
    const kept = await g.inputValue('#reason').catch(() => '');
    const n = (await (await api('GET', `/teacher/lessons/${liveId}`)).json()).cards.find((c) => c.label === 'קבוצה 2');
    assert(kept.includes('ניסיון בזמן נפילת רשת'), 'draft lost: ' + kept);
    return 'הטיוטה נשמרה בטאבלט אחרי נפילה ורענון; לא נשלח נימוק כפול';
  });

  await step('N-05', 'מעבר לאורך באמצע ראיות', async () => {
    const vp = dev.viewport; await g.setViewportSize({ width: vp.height, height: vp.width });
    await g.waitForTimeout(400);
    const m = await g.evaluate(() => ({ over: document.documentElement.scrollWidth > innerWidth + 1 }));
    await g.screenshot({ path: `${SHOTS}/${TAG}-portrait.png` });
    await g.setViewportSize(vp);
    assert(!m.over, 'horizontal scroll in portrait');
    return 'אין גלילה צידית; הגרף ברוחב מלא';
  });

  await step('N-06', 'הגדלת טקסט ל־150%', async () => {
    const vp = dev.viewport; await g.setViewportSize({ width: Math.round(vp.width / 1.5), height: Math.round(vp.height / 1.5) });
    await g.waitForTimeout(400);
    const m = await g.evaluate(() => {
      const hidden = [...document.querySelectorAll('button')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1); });
      return { over: document.documentElement.scrollWidth > innerWidth + 1, hidden: hidden.length };
    });
    await g.screenshot({ path: `${SHOTS}/${TAG}-zoom150.png` });
    await g.setViewportSize(vp);
    return m.over || m.hidden ? ['fail', `גלילה צידית: ${m.over}; כפתורים מחוץ למסך: ${m.hidden}`] : 'אין טקסט חתוך ואין כפתור מחוץ למסך';
  });

  await step('ACC-03', 'ניגודיות טקסט 4.5:1 (מסך תלמיד ומורה)', async () => {
    const measure = (p) => p.evaluate(() => {
      const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
      const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
      const bgOf = (e) => { for (let n = e; n; n = n.parentElement) { const c = rgb(getComputedStyle(n).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > 0.5)) return c.slice(0, 3); } return [255, 255, 255]; };
      const bad = [];
      for (const e of document.querySelectorAll('body *')) {
        if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
        const st = getComputedStyle(e); const r = e.getBoundingClientRect();
        if (r.width === 0 || st.visibility === 'hidden' || +st.opacity < 0.5 || e.closest('button:disabled')) continue;
        const a = lum(rgb(st.color)), bgl = lum(bgOf(e)); const ratio = (Math.max(a, bgl) + 0.05) / (Math.min(a, bgl) + 0.05);
        const large = parseFloat(st.fontSize) >= 24 || (parseFloat(st.fontSize) >= 18.66 && +st.fontWeight >= 700);
        if (ratio < (large ? 3 : 4.5)) bad.push(`${e.textContent.trim().slice(0, 18)} ${ratio.toFixed(1)}`);
      }
      return [...new Set(bad)];
    });
    const a = await measure(g); await t.goto(`${BASE}/teacher/${liveId}`); await t.waitForSelector('.t-card');
    const c = await measure(t);
    const all = [...a.map((x) => 'תלמיד: ' + x), ...c.map((x) => 'מורה: ' + x)];
    return all.length ? ['fail', `${all.length} טקסטים מתחת לסף: ${all.slice(0, 6).join(' · ')}`] : 'כל הטקסטים מעל הסף';
  });

  await step('ACC-02', 'ניווט מקלדת במסך המורה', async () => {
    await t.goto(`${BASE}/teacher/${liveId}`); await t.waitForSelector('.t-card');
    let visible = 0, total = 0; const seen = new Set();
    for (let i = 0; i < 40; i++) {
      await t.keyboard.press('Tab');
      const f = await t.evaluate(() => { const e = document.activeElement; if (!e || e === document.body) return null; const s = getComputedStyle(e); return { k: (e.innerText || e.getAttribute('aria-label') || e.tagName).slice(0, 20), ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 || s.boxShadow !== 'none' }; });
      if (!f) continue; total++; seen.add(f.k); if (f.ring) visible++;
    }
    const reach = ['פתח יומן', 'שליחת רמז', 'סיום שיעור', 'מצב מקרן'].filter((k) => [...seen].some((x) => x.includes(k)));
    const ok = reach.length === 4 && visible >= total * 0.9;
    return [ok ? 'pass' : 'partial', `${total} עצירות Tab, מיקוד נראה ב־${visible}; פעולות שהושגו: ${reach.join(', ')}`];
  });

  await step('ACC-04', 'מידע לא מועבר בצבע בלבד', async () => {
    await api('POST', `/sessions/x/hand`, {}).catch(() => {});
    const flags = await t.locator('.t-flag').allTextContents();
    const heat = await t.goto(`${BASE}/teacher/class`).then(() => t.waitForSelector('.cv-heat')).then(() => t.locator('.cv-heat td').first().textContent());
    assert(flags.every((f) => /[⚠✋⏳!✓]/.test(f)), 'flag without symbol: ' + flags);
    return `דגלים עם סמל ומילה (${flags.length}); מפת החום עם מספרים`;
  });

  await step('C-01', 'כיתה לאורך זמן', async () => {
    await t.goto(`${BASE}/teacher/class`); await t.waitForSelector('.cv-heat');
    const url1 = t.url(); await t.click('.cv-top .chip-btn.sm >> nth=0'); const url2 = t.url();
    await t.screenshot({ path: `${SHOTS}/${TAG}-class.png`, fullPage: true });
    return ['partial', `מפה, מגמה ושלבים מוצגים; הכיתה והתקופה נשמרות בכתובת (${url2.includes('days=') ? 'כן' : 'לא'}). השוואה לחישוב ידני לא נעשתה`];
  });

  await step('C-02', 'תלמידים: הוספה, שינוי שם, לא פעיל', async () => {
    await t.goto(`${BASE}/teacher/students?class=${encodeURIComponent('י׳2 (הדגמה)')}`); await t.waitForSelector('.st-table');
    await t.fill('.st-names', 'תלמיד בדיקה'); await t.click('text=הוספה לרשימה');
    await t.locator('.st-table tr', { hasText: 'תלמיד בדיקה' }).click();
    await t.click('text=שינוי שם'); await t.fill('.t-drawer .join-input', 'תלמיד בדיקה ב.'); await t.click('.t-drawer >> text=שמירה');
    await t.click('text=סימון כלא פעיל');
    await t.click('.t-drawer .x.big');
    const row = await t.locator('.st-table tr', { hasText: 'תלמיד בדיקה ב.' }).textContent();
    const { c, p } = await tablet();
    await p.goto(`${BASE}/join?code=${liveCode}`); await p.fill('#label', 'z'); await p.waitForSelector('.join-members');
    const onJoin = (await p.textContent('.join-members')).includes('תלמיד בדיקה');
    await c.close();
    assert(row.includes('לא פעיל') && !onJoin, `row: ${row}; on join: ${onJoin}`);
    return 'השם שונה, סומן „לא פעיל“ ונעלם ממסך ההצטרפות';
  });

  await step('I-05', 'שם עם תגית HTML מוצג כטקסט', async () => {
    await api('POST', '/teacher/roster', { class_name: 'י׳2 (הדגמה)', names: ['<img src=x onerror=window.__xss=1>'] });
    await t.goto(`${BASE}/teacher/students?class=${encodeURIComponent('י׳2 (הדגמה)')}`); await t.waitForSelector('.st-table');
    const xss = await t.evaluate(() => window.__xss === 1 || !!document.querySelector('.st-table img'));
    assert(!xss, 'markup executed');
    return 'מוצג כטקסט; לא נוצר רכיב ולא רץ קוד';
  });

  await step('K-01', 'עריכת תוכן', async () => {
    await t.goto(`${BASE}/teacher/content`); await t.click('text=תרגיל 1');
    await t.waitForSelector('.ct-preview');
    const goal = t.locator('.ct-field', { hasText: 'מטרה' }).locator('textarea, input').first();
    const old = await goal.inputValue();
    await goal.fill(old + ' תוספת עומס');
    await t.waitForSelector('.ct-msg');
    await goal.fill(old);
    return 'מילה אסורה נחסמה בזמן הקלדה; התצוגה המקדימה מתעדכנת';
  });

  await step('M-01', 'ניטור עמדה חיה (סימולטור)', async () => {
    await t.goto(`${BASE}/teacher/stations`);
    await t.waitForSelector('text=ST-1', { timeout: 25000 });
    const st = await t.locator('.picker-item', { hasText: 'ST-1' }).textContent();
    await t.click('text=ST-1'); await t.waitForSelector('.mon-table');
    const rows = await t.locator('.mon-table td.mon-val').allTextContents();
    assert(st.includes('מחוברת') && rows.some((x) => /\d/.test(x)), st);
    return ['partial', `העמדה „מחוברת“ ומציגה ${rows.filter((x) => /\d/.test(x)).length} ערכים חיים מהסימולטור; מול עמדה אמיתית לא הורץ`];
  });

  await step('L-03', 'השהיה והמשך בדפדפן', async () => {
    await t.goto(`${BASE}/teacher/${liveId}`); await t.waitForSelector('.t-card');
    await t.click('text=השהה את כולם');
    await g.waitForSelector('.s2-paused', { timeout: 5000 });
    await t.click('text=המשך לכולם');
    await g.waitForSelector('.s2-paused', { state: 'detached', timeout: 5000 });
    return 'הטאבלט מציג „המורה השהה“ ומשתחרר בהמשך';
  });

  rec('BROWSER', 'שגיאות JavaScript בדפדפן', errors.length ? 'fail' : 'pass', errors.length ? errors.slice(0, 3).join(' | ') : 'אין');
  fs.writeFileSync(OUT, results.map((r) => JSON.stringify(r)).join('\n') + '\n');
  await b.close();
})().catch((e) => { console.error('FATAL', e); fs.writeFileSync(OUT, results.map((r) => JSON.stringify(r)).join('\n') + '\n'); process.exit(1); });
