// Tutorial video with narration, on the real system: the student tablet and the teacher's screen side by
// side, Hebrew captions and a synthetic Hebrew voice (tts.py). One video per chapter; make_video.sh adds
// the voice and joins the chapters into one full video.
//   node studio.js <base-url> <out-dir>
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const BASE = process.argv[2] || 'http://127.0.0.1:8003';
const OUT = process.argv[3] || path.join(__dirname, 'out');
const TTS = path.join(__dirname, 'tts.py');
const CLASS = 'י׳2 (הדגמה)';
const RATE = process.env.TTS_RATE || '140';
const DRY = process.env.DRY === '1';   // quick check of the script: no voice, short pauses
const VOICE = process.env.VOICE === '1'; // narration off by default (owner's choice): captions only

let page, ctx, t0, events, state = null, voiceN = 0;
const sleep = (ms) => page.waitForTimeout(ms);
const ST = () => page.frame({ name: 'st' });
const TE = () => page.frame({ name: 'te' });
const shared = {};   // lesson code and ids, group urls

/* ---------------------------------------------------------------- narration */
function voice(text) {
  if (DRY) return { wav: '', dur: 0.1 };
  if (!VOICE) return { wav: '', dur: 1.2 + text.length * 0.062 };   // reading time of the caption
  const wav = path.join(OUT, 'voice', `v${String(++voiceN).padStart(4, '0')}.wav`);
  const dur = parseFloat(execFileSync('python3', [TTS, wav, text, RATE]).toString());
  return { wav, dur };
}
// Caption + voice; optional highlight ring in one of the frames. Waits for the voice to finish.
async function say(kicker, text, opts = {}) {
  const v = voice(opts.speak || text);
  let ring = null;
  if (opts.ring) ring = await mark(opts.ring[0], opts.ring[1]);
  if (v.wav) events.push({ t: Date.now() - t0, wav: v.wav });
  await page.evaluate(([k, t]) => window.studio.caption(k, t), [kicker, text]);
  await sleep(Math.max(1500, v.dur * 1000 + 450));
  await page.evaluate(() => window.studio.hide());
  if (ring) await ring.evaluate((el) => el.classList.remove('tour-ring')).catch(() => {});
  await sleep(250);
}
async function card(n, h, s) {
  const v = voice(`${n}. ${h}. ${s}`);
  if (v.wav) events.push({ t: Date.now() - t0, wav: v.wav });
  await page.evaluate(([a, b, c]) => window.studio.card(a, b, c), [n, h, s]);
  await page.evaluate((t) => window.studio.chapter(t), `${n} · ${h}`);
  await sleep(Math.max(3000, v.dur * 1000 + 600));
  await page.evaluate(() => window.studio.uncard());
  await sleep(500);
}

/* ---------------------------------------------------------------- actions inside the frames */
const frameOf = (f) => (f === 'st' ? ST() : TE());
const loc = (f, sel) => (typeof sel === 'string' ? frameOf(f).locator(sel).first() : sel);
async function mark(f, sel) {
  const l = loc(f, sel);
  await l.waitFor({ state: 'visible', timeout: 40000 });
  await l.scrollIntoViewIfNeeded().catch(() => {});
  await l.evaluate((el) => el.classList.add('tour-ring'));
  await pointAt(f, l);
  return l;
}
async function pointAt(f, l) {
  const c = await l.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + Math.min(r.height / 2, 40) }; });
  await page.evaluate(([n, x, y]) => window.studio.move(n, x, y), [f, c.x, c.y]);
  await sleep(DRY ? 50 : 750);
  return c;
}
async function clickFx(f, l) {
  const c = await pointAt(f, l);
  await page.evaluate(([n, x, y]) => window.studio.click(n, x, y), [f, c.x, c.y]);
  await sleep(DRY ? 50 : 300);
}
async function tap(f, sel, pause = 600) {
  const l = await mark(f, sel);
  await sleep(300);
  await clickFx(f, l);
  await l.click();
  await l.evaluate((el) => el.classList.remove('tour-ring')).catch(() => {});
  await sleep(pause);
}
async function type(f, sel, text, delay = 45) {
  const l = await mark(f, sel);
  await clickFx(f, l);
  await l.click();
  await l.pressSequentially(text, { delay });
  await l.evaluate((el) => el.classList.remove('tour-ring')).catch(() => {});
  await sleep(400);
}
async function go(f, url) { await frameOf(f).goto(BASE + url); await sleep(900); }
const mode = (m) => page.evaluate((x) => window.studio.mode(x), m);

/* ---------------------------------------------------------------- background groups (no browser) */
const jar = {};
async function api(method, url, body) {
  const m = url.match(/^\/sessions\/([0-9a-f]+)/);
  const headers = { 'content-type': 'application/json' };
  if (m && jar[m[1]]) headers.cookie = jar[m[1]];
  const r = await fetch(BASE + '/api' + url, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get('set-cookie');
  if (sc) { const pm = sc.match(/Path=\/api\/sessions\/([0-9a-f]+)/i); if (pm) jar[pm[1]] = sc.split(';')[0]; }
  if (!r.ok) throw new Error(`${method} ${url} ${r.status} ${await r.text()}`);
  return r.json();
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function joinGroup(label, names) {
  const roster = (await api('GET', `/join/${shared.code}`)).roster;
  const s = await api('POST', '/join', { code: shared.code, label, members: roster.filter((r) => names.includes(r.name)).map((r) => r.id) });
  await api('POST', `/sessions/${s.id}/safety_ack`);
  for (const i of s.station_check.items) await api('POST', `/sessions/${s.id}/station_check`, { key: i.key, result: 'ok' });
  return s.id;
}
async function toEvidence(sid, hyp) {
  await api('POST', `/sessions/${sid}/theory`, { choice: 0 });
  await api('POST', `/sessions/${sid}/advance`);
  await api('POST', `/sessions/${sid}/prediction`, { directions: { speed_rpm: 'down' } });
  await api('POST', `/sessions/${sid}/advance`);
  for (let i = 0; i < 60; i++) { try { await api('POST', `/sessions/${sid}/advance`); break; } catch (e) { await wait(500); } }
  await api('POST', `/sessions/${sid}/hypothesis`, { code: hyp });
  await api('POST', `/sessions/${sid}/advance`);
}
function backgroundGroups() {
  // Group C keeps a wrong hypothesis: three rejected reasons -> "keeps being rejected" alert.
  const c = (async () => {
    const sid = await joinGroup('קבוצה ג', ['שירה ג.', 'אדם ח.']);
    await toEvidence(sid, 'H-FREQ');
    const a = await api('POST', `/sessions/${sid}/readings`, { channel: 'speed_rpm', t: 5 });
    const b = await api('POST', `/sessions/${sid}/readings`, { channel: 'speed_rpm', t: 20 });
    for (let i = 0; i < 3; i++) {
      await wait(5000);
      await api('POST', `/sessions/${sid}/advance`);
      await api('POST', `/sessions/${sid}/reason`, { text: 'המהירות ירדה כי התדר בווסת ירד', cited: b.readings.map((r) => r.id) });
    }
  })();
  // Group D works well and finishes.
  const d = (async () => {
    const sid = await joinGroup('קבוצה ד', ['רון ז.', 'ליה ע.', 'גיא נ.']);
    await wait(6000); await toEvidence(sid, 'H-LOAD');
    await api('POST', `/sessions/${sid}/channels/f_drive_hz/open`, { expectation: 'same' });
    await api('POST', `/sessions/${sid}/channels/torque_nm/open`, { expectation: 'up' });
    await api('POST', `/sessions/${sid}/readings`, { channel: 'f_drive_hz', t: 5 });
    await api('POST', `/sessions/${sid}/readings`, { channel: 'f_drive_hz', t: 20 });
    const v = await api('POST', `/sessions/${sid}/readings`, { channel: 'torque_nm', t: 20 });
    await wait(8000); await api('POST', `/sessions/${sid}/advance`);
    await api('POST', `/sessions/${sid}/reason`, { text: 'תדר היציאה נשאר 50 הרץ והמומנט עלה, ולכן הבלם מחזיק חזק יותר', cited: v.readings.map((r) => r.id) });
    await wait(6000);
    await api('POST', `/sessions/${sid}/readings`, { channel: 'torque_nm', t: 30 });
    await api('POST', `/sessions/${sid}/advance`);
    await api('POST', `/sessions/${sid}/exit`, { text: 'כן. כשהעומס עולה ההחלקה גדלה, ולכן המהירות יורדת גם בתדר קבוע.' });
  })();
  return Promise.allSettled([c, d]);
}

/* ---------------------------------------------------------------- chapter frame */
async function chapter(id, fn) {
  const browser = await chromium.launch();
  const dir = path.join(OUT, 'raw', id);
  fs.mkdirSync(dir, { recursive: true });
  ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir, size: { width: 1920, height: 1080 } },
                                   locale: 'he-IL', storageState: state || undefined });
  await ctx.route(BASE + '/__studio', (r) => r.fulfill({ contentType: 'text/html; charset=utf-8', body: fs.readFileSync(path.join(__dirname, 'studio.html'), 'utf8') }));
  await ctx.addInitScript(() => {
    if (window === top) return;
    const add = () => { const s = document.createElement('style');
      s.textContent = '.tour-ring{outline:5px solid #F59E0B!important;outline-offset:3px!important;box-shadow:0 0 0 10px rgba(245,158,11,.28)!important;border-radius:10px}';
      document.documentElement.appendChild(s); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
  });
  page = await ctx.newPage();
  t0 = Date.now(); events = [];
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('dialog', (d) => d.accept());
  await page.goto(BASE + '/__studio');
  try { await fn(); } catch (e) { errors.push('SCRIPT: ' + e.message); console.error(id, e); }
  await sleep(800);
  state = await ctx.storageState();
  const video = page.video();
  await ctx.close(); await browser.close();
  fs.renameSync(await video.path(), path.join(OUT, `${id}.webm`));
  fs.writeFileSync(path.join(OUT, `${id}.json`), JSON.stringify(events));
  console.log(id, 'errors:', JSON.stringify(errors));
  if (errors.some((e) => e.startsWith('SCRIPT'))) process.exitCode = 1;
}

/* ================================================================ chapters */
(async () => {
  fs.mkdirSync(path.join(OUT, 'voice'), { recursive: true });

  await chapter('01-intro', async () => {
    await mode('teacher');
    await card('פרק 1', 'היכרות עם המערכת', 'מה המערכת עושה, מי משתמש בה, ואיך נכנסים');
    await go('te', '/');
    await say('מה זה מנטור מעבדה', 'מנטור מעבדה מלווה קבוצות תלמידים בעמדת ניסוי במעבדת הפיזיקה. בעמדה יש מנוע תלת פאזי, וסת תדר ובלם.');
    await say('איך זה עובד', 'בעמדה משתנה משהו, והתלמידים צריכים לגלות מה השתנה, רק מתוך המדידות. המנטור שואל שאלות, אבל לא מגלה תשובות.');
    await say('ארבע כניסות', 'מהעמוד הראשי נכנסים למסך המורה, להצטרפות של קבוצה לעמדה, לתרגול בלי שיעור, ולניטור העמדות.', { ring: ['te', '.picker-list'] });
    await go('te', '/teacher/login');
    await say('כניסת מורים', 'כל מורה נכנסת עם שם משתמש וסיסמה. תלמידים לא צריכים סיסמה: הם מצטרפים עם קוד של שיעור.', { ring: ['te', '.join-box'] });
    await type('te', '#u', 'rita', 90);
    await type('te', '#p', 'demo-password', 35);
    await tap('te', 'button[type=submit]', 1500);
    await say('מסך הבית של המורה', 'כאן רואים את השיעור החי, את השיעור הבא ואת כל השיעורים. למעלה יש חמש לשוניות: היום, הכנת שיעור, כיתות, עמדות ותוכן.', { ring: ['te', '.t-tabs'] });
    await say('חזרה לעמוד הראשי', 'בכל מסך יש כפתור עמוד ראשי, שמחזיר לעמוד הכניסה.', { ring: ['te', '.home-link'] });
  });

  await chapter('02-prep', async () => {
    await mode('teacher');
    await card('פרק 2', 'הכנת שיעור', 'אשף בחמישה צעדים: כיתה, תרגיל, תצוגה מקדימה, הגדרה ובטיחות, עזרה וציון');
    await go('te', '/teacher/prep');
    await say('צעד 1: כיתה ועמדות', 'בוחרים כיתה, תאריך ומספר קבוצות.', { ring: ['te', '.prep-row'] });
    await tap('te', `.prep-row .chip-btn:has-text("${CLASS}")`, 500);
    await tap('te', '.prep-nav .primary', 900);
    await say('צעד 2: תרגיל', 'בוחרים תרגיל. ליד כל תרגיל רואים אם התוכן מאושר או עדיין טיוטה.', { ring: ['te', '.picker-list'] });
    await tap('te', 'button.picker-item:has-text("תרגיל 1 ·")', 500);
    await tap('te', '.prep-nav .primary', 1000);
    await say('צעד 3: תצוגה מקדימה', 'כך המורה רואה מראש מה התלמידים יעברו, שלב אחר שלב. אצל התלמידים מופיע רק המספר של התרגיל, בלי השם, כדי לא לחשוף את התשובה.', { ring: ['te', '.pv-flow'] });
    await tap('te', '.pv-keytoggle input', 700);
    await say('המפתח למורה בלבד', 'המורה יכולה לפתוח את מפתח התשובות: הסיבה, הראיות הנדרשות והמסקנה. התלמידים לא מקבלים את המידע הזה לעולם.', { ring: ['te', '.pv-detail'] });
    await tap('te', '.prep-nav .primary', 1000);
    await say('צעד 4: הגדרת העמדה', 'מצב ההתחלה של כל רכיב בעמדה, לפי מסלול האנרגיה מהרשת ועד הבלם. כך המורה או הלבורנט מכינים את העמדה לפני השיעור.', { ring: ['te', '.ss-path'] });
    await say('קריאות צפויות', 'אלה הערכים שאמורים להופיע בצגי העמדה לפני שמתחילים. התלמידים יבדקו אותם בעצמם.', { ring: ['te', '.ss-expect'] });
    await say('בדיקת בטיחות', 'המערכת בודקת את ההקלטה מול מעטפת הבטיחות של המנוע. בתרגיל הזה הכול בתוך המעטפת.', { ring: ['te', '.env'] });
    await tap('te', '.prep-check input', 500);
    await say('תדריך ובדיקת עמדה', 'שתי אפשרויות לכל השיעור: תדריך בטיחות קצר שהקבוצה מאשרת בטאבלט, ובדיקה של צגי העמדה מול הערכים הצפויים. אם העמדה לא פועלת בשיעור, מכבים את הבדיקה.', { ring: ['te', '.prep-check >> nth=2'] });
    await tap('te', '.prep-nav .primary', 1000);
    await say('צעד 5: עזרה וציון', 'כמה רמזים מותר, אם מותר לשאול את המנטור שאלה פתוחה, ואם מורידים נקודה על כל רמז.', { ring: ['te', '.t-section'] });
    await tap('te', 'text=פתיחת השיעור עכשיו', 1800);
    shared.code = (await TE().textContent('.t-code-n')).trim();
    shared.lesson = new URL(TE().url()).pathname;
    await say('השיעור פתוח', 'המערכת יצרה קוד בן שש ספרות וקוד ריבועי לסריקה. הקבוצות מקלידות את הקוד בטאבלט כדי להצטרף.', { ring: ['te', '.t-code'] });
  });

  await chapter('03-start', async () => {
    await mode('split');
    await card('פרק 3', 'קבוצה מתחילה לעבוד', 'הצטרפות, בטיחות, בדיקת העמדה, רקע, תחזית וצפייה. משמאל: מה המורה רואה באותו זמן');
    await go('te', shared.lesson);
    await go('st', `/join?code=${shared.code}`);
    await say('הצטרפות', 'בטאבלט מקלידים את קוד השיעור ואת שם הקבוצה, וכל תלמיד מסמן את השם שלו.', { ring: ['st', '.join-box'] });
    await type('st', '#label', 'קבוצה א', 70);
    for (const nm of ['נועה כ.', 'עומר ל.', 'דנה ש.']) await tap('st', `.join-members >> text=${nm}`, 250);
    await tap('st', '.join-box .primary', 1800);
    shared.station = new URL(ST().url()).pathname;
    await say('חמישה שלבים', 'בראש הטאבלט חמשת השלבים: הכנה, רקע, תחזית וצפייה, חקירה וסיכום. במסך המורה כבר מופיע כרטיס של הקבוצה.', { ring: ['st', '.s2-phases'] });
    await say('בטיחות', 'הקבוצה קוראת שלושה כללי בטיחות ומאשרת כל אחד. ליד כל כלל יש כפתור עם האות איי, שמסביר למה הוא חשוב.', { ring: ['st', '.s2-list'], speak: 'הקבוצה קוראת שלושה כללי בטיחות ומאשרת כל אחד. ליד כל כלל יש כפתור הסבר, שמסביר למה הוא חשוב.' });
    await tap('st', '.tip summary', 1500);
    await tap('st', '.s2-title', 300);
    for (const b of await ST().locator('.s2-toggle').all()) await tap('st', b, 250);
    await say('כדי להמשיך', 'בתחתית כל מסך כתוב מה חסר כדי להמשיך. הכפתור נפתח רק כשהכול מסומן.', { ring: ['st', '.s2-bar'] });
    await tap('st', '.s2-go', 1200);
    await say('בדיקת העמדה', 'המורה הכין את העמדה. הקבוצה מסתכלת על הצגים בעמדה, ומשווה כל ערך לערך הצפוי.', { ring: ['st', '.s2-list'] });
    await tap('st', '.s2-toggle.okc', 500);
    await say('מקרה קצה: ערך לא תואם', 'נניח שמהירות הציר בצג לא תואמת לצפוי. הקבוצה מסמנת לא תואם.');
    await tap('st', '.s2-toggle.badc', 1800);
    await say('מה המורה רואה', 'אצל המורה הקבוצה מבקשת עזרה, ובהתראות כתוב בדיוק איזה ערך לא תואם, ומה הערך הצפוי.', { ring: ['te', '.t-alerts'] });
    await say('אחרי התיקון', 'המורה ניגשת לעמדה ומתקנת. הקבוצה לוחצת שינוי, ומסמנת תואם.');
    await tap('st', '.s2-state.bad .s2-link', 600);
    for (let i = 0; i < 4 && await ST().locator('.s2-toggle.okc').count(); i++) await tap('st', '.s2-toggle.okc', 400);
    await tap('te', 'button:has-text("טיפלתי")', 600).catch(() => {});
    await tap('st', '.s2-go', 1200);
    await say('רקע', 'כרטיס ידע אחד בכל פעם. מילה עם קו מנוקד היא מונח מהמילון: מקישים עליה ומקבלים הגדרה קצרה.', { ring: ['st', '.s2-card'] });
    await tap('st', '.term summary', 1800);
    await tap('st', '.s2-title', 300);
    await tap('st', '.s2-next', 900); await tap('st', '.s2-next', 900);
    await say('שאלת הבנה', 'תשובה שגויה מקבלת הפניה לכרטיס הרלוונטי, ולא את התשובה הנכונה.', { ring: ['st', '.s2-q'] });
    await tap('st', '.s2-opt:has-text("1,500")', 1300);
    await tap('st', '.s2-opt:has-text("1,200")', 1000);
    await tap('st', '.s2-go', 1200);
    await say('תחזית', 'לפני שרואים נתונים, הקבוצה מנחשת מה יקרה לכל ערך. אין כאן תשובה נכונה או לא נכונה.', { ring: ['st', '.s2-list'] });
    const rows = ST().locator('.s2-list .s2-row');
    await tap('st', rows.nth(0).locator('.s2-opt').nth(1), 300);
    await tap('st', rows.nth(1).locator('.s2-opt').nth(1), 300);
    await tap('st', rows.nth(2).locator('.s2-opt').nth(0), 300);
    await tap('st', '.s2-go', 800);
    await say('צפייה', 'ההקלטה מתנגנת ונעצרת בדיוק ברגע השינוי. את ההמשך הקבוצה תראה רק בסוף.', { ring: ['st', '.s2-figure'] });
    await ST().waitForSelector('.s2-hyps', { timeout: 40000 });
    await say('השערה', 'עכשיו בוחרים הסבר אחד. ליד כל השערה יש הסבר קצר במילים פשוטות. נניח שהקבוצה בוחרת: תדר היציאה השתנה. זו טעות נפוצה.', { ring: ['st', '.s2-hyps'] });
    await tap('st', '.s2-hyp button:has-text("תדר היציאה השתנה")', 600);
    await say('מה המורה רואה', 'בכרטיס של הקבוצה המורה רואה את השלב, כמה זמן הקבוצה בו, ואת ההשערה האחרונה.', { ring: ['te', '.t-card'] });
  });

  await chapter('04-investigate', async () => {
    await mode('split');
    await card('פרק 4', 'חקירה, נימוק וסיכום', 'קריאות מהגרף, נימוק שלא התקבל, רמז מהמורה, שינוי השערה, ונימוק שהתקבל');
    await go('te', shared.lesson); await go('st', shared.station);
    await tap('st', '.s2-go', 1200);
    await say('חקירה', 'מימין רשימת ערוצים, באמצע הגרף של הערוץ שנבחר. ליד כל ערוץ יש הסבר מה הוא מודד.', { ring: ['st', '.s2-chans'] });
    await say('שמירת קריאה', 'שני כפתורים גדולים שומרים קריאה מהאזור שלפני השינוי ומהאזור שאחריו. אפשר גם לגרור על הגרף ולבחור שנייה אחרת.', { ring: ['st', '.s2-save'] });
    await tap('st', '.s2-save-btn.before', 600); await tap('st', '.s2-save-btn.after', 900);
    await say('הקריאות שלכם', 'כל קריאה שנשמרה מופיעה כאן, עם אישור קצר.', { ring: ['st', '.s2-tray'] });
    await tap('st', '.s2-go', 1100);
    await say('נימוק', 'הקריאות כבר מסומנות. אפשר להתחיל ממשפט מוכן, ולהשלים במילים של הקבוצה.', { ring: ['st', '.s2-panel.grow'] });
    await tap('st', '.s2-starter', 300);
    await type('st', '#reason', 'המהירות ירדה כי התדר ירד', 45);
    await tap('st', '.s2-go', 1500);
    await say('נימוק שלא התקבל', 'מנוע האבחון קובע שהנימוק לא נתמך בראיות. הקבוצה מקבלת שאלה מכוונת, לא תשובה, וחוזרת לחקירה. בכל ניסיון נוסף ההכוונה נעשית ברורה יותר.', { ring: ['st', '.s2-alert'] });
    await say('מה המורה רואה', 'אצל המורה מופיעה התפיסה השגויה, עם שאלה שאפשר לשאול את הקבוצה בעל פה.', { ring: ['te', '.t-alerts'] });
    const cardA = TE().locator('.t-card', { hasText: 'קבוצה א' });
    await tap('te', cardA.locator('button:has-text("תן רמז")'), 700);
    await say('רמז מהמורה', 'המורה פותחת את חלונית הרמז. רואים את הרמז הבא בסולם, ואפשר גם לכתוב רמז במילים שלכם. הכפתור נושא את שם הקבוצה, כך שהרמז לא יגיע לקבוצה אחרת.', { ring: ['te', '.t-hint-panel'] });
    await tap('te', '.t-hint-panel .primary', 1500);
    await say('הרמז הגיע', 'בטאבלט הרמז מופיע בצד, מסומן מהמורה.', { ring: ['st', '.hint'] });
    await tap('st', '.s2-chan:has-text("תדר יציאה")', 700);
    await say('ציפייה לפני שרואים', 'לפני שפותחים ערוץ חדש, הקבוצה אומרת מה היא מצפה לראות. הקבוצה מצפה שהתדר ירד.', { ring: ['st', '.s2-expect-card'] });
    await tap('st', '.s2-expect-card .s2-opt:has-text("ירד")', 1300);
    await say('סתירה בנתונים', 'הגרף מראה שהתדר לא השתנה. המנטור שואל אם זה מתיישב עם ההשערה, והקבוצה יכולה לשנות השערה.', { ring: ['st', '.s2-alert'] });
    await tap('st', '.s2-hypline .s2-ghost', 600);
    await tap('st', '.s2-hyp-pop .s2-hyp button:has-text("מומנט העומס השתנה")', 900);
    await say('שינוי השערה', 'הקבוצה שינתה השערה בעקבות הנתונים, בלי רמז. המחוון מזכה על זה, כי זו בדיוק החשיבה שהשיעור מלמד.');
    await tap('st', '.s2-save-btn.before', 500); await tap('st', '.s2-save-btn.after', 600);
    await tap('st', '.s2-chan:has-text("מומנט")', 600);
    await tap('st', '.s2-expect-card .s2-opt:has-text("יעלה")', 1100);
    await tap('st', '.s2-save-btn.after', 800);
    await tap('st', '.s2-go', 1100);
    await type('st', '#reason', 'תדר היציאה נשאר 50 הרץ והמומנט עלה, ולכן הבלם מחזיק חזק יותר', 30);
    await tap('st', '.s2-go', 1600);
    await say('בדיקה חוזרת', 'נימוק נכון לא מסיים את התרגיל. ההקלטה ממשיכה, והקבוצה בודקת שהמסקנה מחזיקה גם בנתונים החדשים.', { ring: ['st', '.s2-figure'] });
    await ST().waitForFunction(() => !document.querySelector('.s2-save-btn.after')?.hasAttribute('disabled'), null, { timeout: 40000 });
    await sleep(2500);
    await tap('st', '.s2-save-btn.after', 800);
    await tap('st', '.s2-go', 1100);
    await say('שאלה אחרונה', 'שאלת יציאה אחת, במילים של הקבוצה.', { ring: ['st', '.s2-panel.grow'] });
    await type('st', '#exit', 'כן, כשהעומס עולה ההחלקה גדלה ולכן המהירות יורדת', 30);
    await tap('st', '.s2-go', 1500);
    await say('סיכום לקבוצה', 'מה גילו, אילו ראיות הכריעו, התחזית מול מה שקרה באמת, ועצה אחת לפעם הבאה.', { ring: ['st', '.s2-summary'] });
    await say('מה המורה רואה', 'הכרטיס של הקבוצה מסומן הושלם, והמערכת כבר מציעה ציון.', { ring: ['te', '.t-card'] });
  });

  await chapter('05-edge', async () => {
    await mode('split');
    await card('פרק 5', 'מקרי קצה ובטיחות', 'יד מורמת, שאלה למנטור, ניסיון לחלץ תשובה, סכנה בעמדה, השהיה, ניתוק רשת וקבוצה שנתקעת');
    const bg = backgroundGroups();
    await go('te', shared.lesson);
    await go('st', `/join?code=${shared.code}`);
    await type('st', '#label', 'קבוצה ב', 60);
    for (const nm of ['יואב מ.', 'מאיה ר.']) await tap('st', `.join-members >> text=${nm}`, 200);
    await tap('st', '.join-box .primary', 1500);
    // Through preparation and background quickly: this chapter is about what can go wrong.
    await say('קיצור דרך', 'את ההכנה כבר ראינו בפרק 3, אז עוברים עליה מהר.');
    for (const b of await ST().locator('.s2-toggle').all()) await tap('st', b, 150);
    await tap('st', '.s2-go', 700);
    while (await ST().locator('.s2-toggle.okc').count()) await tap('st', '.s2-toggle.okc', 200);
    await tap('st', '.s2-go', 700);
    await say('יד מורמת', 'הקבוצה צריכה עזרה. כפתור צריכים את המורה נמצא תמיד באותו מקום בצד, ולא נעלם כשגוללים.', { ring: ['st', '.hand-btn'] });
    await tap('st', '.hand-btn', 1600);
    await say('מה המורה רואה', 'בראש מסך המורה מופיעה רצועה עם הקבוצות שמחכות, וכמה זמן הן מחכות. אחרי שהמורה ניגשת, היא לוחצת טיפלתי.', { ring: ['te', 'button:has-text("טיפלתי")'] });
    await tap('te', 'button:has-text("טיפלתי")', 1000);
    const sid = new URL(ST().url()).pathname.split('/')[2];
    const post = (u, d) => ctx.request.post(`${BASE}/api/sessions/${sid}/${u}`, { data: d || {} });
    await post('theory', { choice: 0 }); await post('advance'); await post('prediction', { directions: { speed_rpm: 'down' } }); await post('advance');
    await ST().waitForSelector('.s2-hyps', { timeout: 40000 });
    await say('שאלה למנטור', 'בצד יש תיבה לשאלה חופשית. נניח שהקבוצה מנסה לקבל את התשובה ישירות.', { ring: ['st', '.s2-ask'] });
    await type('st', '#ask', 'מה התשובה?', 60);
    await tap('st', '.s2-ask button', 2000);
    await say('המנטור לא מגלה', 'המנטור מחזיר את הקבוצה לנתונים, ולא נותן תשובה. כשמחברים את Claude, הוא מנסח את התשובה, אבל כל ניסוח נבדק מול רשימת המילים שאסור לכתוב.', { ring: ['st', '.s2-bubble'], speak: 'המנטור מחזיר את הקבוצה לנתונים, ולא נותן תשובה. כשמחברים מודל שפה, הוא מנסח את התשובה, אבל כל ניסוח נבדק מול רשימת המילים שאסור לכתוב.' });
    await say('סכנה בעמדה', 'עכשיו מקרה בטיחות. תלמיד כותב שהמנוע מריח שרוף. המערכת מזהה מילת סכנה עוד לפני כל מודל.');
    await type('st', '#ask', 'המנוע מריח שרוף', 60);
    await tap('st', '.s2-ask button', 1800);
    await say('עצירה מלאה', 'הטאבלט מציג מסך עצירה מלא: עצרו, הרחיקו ידיים מהעמדה. אותו דבר קורה בלחיצה על הכפתור האדום, בעיה בעמדה.', { ring: ['st', '.hold-screen'] });
    await say('מה המורה רואה', 'אצל המורה מופיעה התראה אדומה בראש המסך. רק המורה משחררת, אחרי שבדקה את העמדה.', { ring: ['te', '.t-distress'] });
    await tap('te', 'button:has-text("בדקתי, אפשר להמשיך")', 1600);
    await say('השהיה לכל הכיתה', 'כשהמורה רוצה את תשומת הלב של כולם, היא משהה את כל הקבוצות בלחיצה אחת.', { ring: ['te', 'button:has-text("השהה את כולם")'] });
    await tap('te', 'button:has-text("השהה את כולם")', 1800);
    await say('עיניים אל המורה', 'כל הטאבלטים מציגים מסך השהיה. המורה ממשיכה לכולם באותה דרך.', { ring: ['st', '.s2-paused'] });
    await tap('te', 'button:has-text("המשך לכולם")', 1200);
    await say('ניתוק רשת', 'אם הרשת נופלת, הטאבלט מציג מתחבר מחדש, והעבודה נשמרת. כשהקשר חוזר ההודעה נעלמת.');
    await ctx.setOffline(true);
    await ST().waitForSelector('.offline', { timeout: 10000 }).catch(() => {});
    await say('מתחבר מחדש', 'כך זה נראה בזמן הניתוק.', { ring: ['st', '.offline'] });
    await ctx.setOffline(false);
    await sleep(2500);
    await bg;
    await go('te', shared.lesson);
    await say('קבוצה שנתקעת', 'קבוצה ג שלחה שלושה נימוקים שלא התקבלו. המורה מקבלת התראה, עם מה שחסר לקבוצה ועם שאלה לשאול אותה.', { ring: ['te', '.t-alerts'] });
    await say('סדר קבוע', 'הכרטיסים ממוינים לפי מספר הקבוצה ולא קופצים. קבוצות שדורשות תשומת לב מופיעות ברצועה נפרדת מעל הכרטיסים.', { ring: ['te', '.t-cards'] });
  });

  await chapter('06-grades', async () => {
    await mode('teacher');
    await card('פרק 6', 'ציונים, מקרן וסיום שיעור', 'מחוון מוצע עם הסבר לכל ציון, אישור, ייצוא, מצב מקרן וסיום');
    await go('te', shared.lesson);
    await say('מחוון כיתתי', 'לכל קבוצה ציון מוצע בארבעה היבטים: השערה ותחזית, בחירת בדיקה, איכות ראיה, ומסקנה ובדיקה חוזרת.', { ring: ['te', '.t-cell'] });
    await tap('te', '.t-cell', 1200);
    await say('למה הציון הזה', 'הקשה על תא מראה את ההסבר. כך המורה יכולה להסביר כל ציון לתלמיד, להורה או למפקח.', { ring: ['te', '.t-why'] });
    const cardA = TE().locator('.t-card', { hasText: 'קבוצה א' });
    await tap('te', cardA.locator('text=פתח יומן'), 1400);
    await say('יומן הקבוצה', 'כל מה שהקבוצה עשתה, לפי הסדר: תחזית, השערות, קריאות, נימוקים, רמזים וסתירות. בראש היומן המסקנה המצופה, למורה בלבד.', { ring: ['te', '.t-drawer'] });
    await say('אישור ציון', 'הציון הוא הצעה. המורה יכולה לשנות כל היבט ולהוסיף הערה, ואז לאשר.', { ring: ['te', '.t-rubric'] });
    await tap('te', '.t-drawer >> text=אשר ציון', 1200);
    await tap('te', '.t-drawer .x.big', 800);
    await say('ייצוא ציונים', 'כפתור ייצוא יוצר קובץ לאקסל, עם ציון ועם הערה לכל קבוצה.', { ring: ['te', '.t-export'] });
    await say('עצירה לדיון', 'אפשר לעצור את הכיתה אחרי שלב מסוים לדיון משותף. קבוצה שמגיעה לשם מחכה.', { ring: ['te', '.t-pace'] });
    await tap('te', 'button:has-text("מצב מקרן")', 1500);
    await say('מצב מקרן', 'מסך להקרנה לכיתה: קוד הצטרפות והתקדמות, בלי שמות ובלי תשובות.', { ring: ['te', '.proj'] });
    await tap('te', 'button:has-text("יציאה ממצב מקרן")', 900);
    await tap('te', 'button:has-text("סיום שיעור")', 1500);
    await say('סיום שיעור', 'אחרי אישור, הקוד מפסיק לעבוד. קבוצות שעוד עובדות יכולות לסיים את התרגיל.', { ring: ['te', '.t-lesson'] });
  });

  await chapter('07-more', async () => {
    await mode('teacher');
    await card('פרק 7', 'כיתה, תלמידים, תוכן ועמדות', 'מעקב לאורך זמן, עריכת תרגילים, מחולל תרגילים וניטור עמדה חיה');
    await go('te', '/teacher/class');
    await say('כיתה לאורך זמן', 'כל השיעורים של הכיתה. מפת המחוון מראה כל קבוצה מול כל היבט.', { ring: ['te', '.cv-heat'] });
    await say('תפיסות שגויות', 'כמה קבוצות הראו כל תפיסה שגויה, ואיך זה השתנה משיעור לשיעור.', { ring: ['te', '.cv-mis'] });
    await say('איפה נתקעים', 'כמה זמן לוקח כל שלב, ובאיזה שלב קבוצות נתקעו.', { ring: ['te', '.cv-stages'] });
    await tap('te', '.cn-tabs >> text=תלמידים', 1400);
    await say('תלמידים', 'כל תלמיד בנפרד, גם כשהקבוצות מתחלפות: ממוצע מחוון, מגמה ותפיסות שגויות. רשימת הכיתה נשמרת עם שם תצוגה בלבד.', { ring: ['te', '.st-table'] });
    await go('te', '/teacher/content');
    await tap('te', '.ct-item:has-text("תרגיל 4")', 1300);
    await say('עריכת תוכן', 'עורכים ומאשרים תרגילים ישירות במסך. כל שינוי מחזיר את התרגיל לטיוטה, עד אישור חוזר.', { ring: ['te', '.ct-item.cur'] });
    const goal = TE().locator('.ct-field:has(.ct-label:text-is("מטרה")) textarea');
    await clickFx('te', goal); await goal.click(); await page.keyboard.press('End'); await goal.pressSequentially(' עומס יתר', { delay: 80 });
    await say('חומת התשובה', 'מילה שחושפת את התשובה בטקסט לתלמיד נחסמת מיד, כבר בזמן ההקלדה.', { ring: ['te', '.ct-field:has(.ct-label:text-is("מטרה"))'] });
    await tap('te', '.ct-savebar >> text=ביטול', 800);
    await go('te', '/teacher/content?view=generate');
    await say('מחולל תרגילים', 'מכל הקלטה מתויגת המחולל בונה תרגיל חדש. הצעדים כתובים למעלה, וההקלטות וההצעה מוצגות זו לצד זו.', { ring: ['te', '.gen-steps'] });
    await tap('te', '.gen-rec >> nth=1 >> button.primary', 3500);
    await say('הצעה ובדיקות', 'חמש בדיקות איכות: התאמה לעמדה, חומת התשובה, האם אפשר לפתור, האם ההשערות מובחנות, ובטיחות. רק הצעה שעברה את כולן נכנסת לספרייה, כטיוטה.', { ring: ['te', '.gen-checks'] });
    await go('te', '/teacher/stations');
    await say('עמדות', 'כאן רואים את העמדות שהבקר שלהן שולח נתונים. בהדגמה הזו, סימולטור מדמה עמדה חיה.', { ring: ['te', '.picker-list'] });
    await tap('te', '.picker-item', 1800);
    await say('ניטור עמדה', 'ערכים חיים מכל ערוץ, ומצב מעטפת הבטיחות. המסך לקריאה בלבד: אין ממנו שליטה במכשירים.', { ring: ['te', '.mon-rules'] });
    await card('סוף', 'מנטור מעבדה', 'הכנה, עבודה בעמדה, מעקב חי, ציונים וסיכום לאורך זמן');
  });
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
