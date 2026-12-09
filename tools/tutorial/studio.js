// Tutorial video on the real system, with no narration: large Hebrew captions and a visible mouse that points
// and clicks. The student tablet and the teacher's screen side by side; every flow of the system, from login
// and lesson prep, through a group's inquiry and the teacher's tools, to every type of experiment and the reports.
// One video per chapter; make_video.sh joins them.
//   TOUR=<tour.json from seed_tour.py> node studio.js <base-url> <out-dir>
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE = process.argv[2] || 'http://127.0.0.1:8003';
const OUT = process.argv[3] || path.join(__dirname, 'out');
const CLASS = 'י׳2 (הדגמה)';
const DRY = process.env.DRY === '1';   // quick check of the script: no voice, short pauses

let page, ctx, t0, events, state = null;
const sleep = (ms) => page.waitForTimeout(ms);
const ST = () => page.frame({ name: 'st' });
const TE = () => page.frame({ name: 'te' });
const shared = {};   // lesson code and ids, group urls

/* ---------------------------------------------------------------- narration */
function voice(text) {
  if (DRY) return { wav: '', dur: 0.1 };
  return { wav: '', dur: 1.6 + text.length * 0.068 };   // no narration: time to read the caption
}
// Caption; optional highlight ring (and the mouse) on an element in one of the frames. Waits for the reading time.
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
  try { await fn(); } catch (e) { errors.push('SCRIPT: ' + e.message); console.error(id, e); await page.screenshot({ path: path.join(OUT, `${id}-FAIL.png`) }).catch(() => {}); }
  await sleep(800);
  state = await ctx.storageState();
  const video = page.video();
  await ctx.close(); await browser.close();
  fs.renameSync(await video.path(), path.join(OUT, `${id}.webm`));
  fs.writeFileSync(path.join(OUT, `${id}.json`), JSON.stringify(events));
  console.log(id, 'errors:', JSON.stringify(errors));
  if (errors.some((e) => e.startsWith('SCRIPT'))) process.exitCode = 1;
}


/* ---------------------------------------------------------------- a second group, through the API (no browser) */
const jars = {};
async function api(method, url, body, jar) {
  const headers = { 'content-type': 'application/json' };
  if (jar && jars[jar]) headers.cookie = jars[jar];
  const r = await fetch(BASE + '/api' + url, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get('set-cookie');
  if (sc && jar) jars[jar] = sc.split(';')[0];
  if (!r.ok) throw new Error(`${method} ${url} ${r.status} ${await r.text()}`);
  return r.json();
}

/* ---------------------------------------------------------------- the workbench: a moment on the graph */
const now = async () => Number(((await ST().locator('.wb-run').innerText()).match(/שנייה (\d+)/) || [0, 0])[1]);
async function untilSecond(n) { for (let k = 0; k < 200 && await now() < n; k++) await sleep(400); }
async function pick(t1) {
  const g = ST().locator('.wb-graph-stack svg').last();
  await g.scrollIntoViewIfNeeded();
  const r = await g.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height }; });
  const n = await now(); const xmax = Math.max(30, Math.ceil((n + 8) / 10) * 10);
  const fx = r.x + ((6 + (t1 / xmax) * 688) / 700) * r.w, fy = r.y + r.h / 2;      // inside the tablet frame (its own px)
  await page.evaluate(([x, y]) => window.studio.move('st', x, y), [fx, fy]);
  await page.evaluate(([x, y]) => window.studio.click('st', x, y), [fx, fy]);
  // the frame is scaled on the studio page: map the point to the page and press the real mouse there
  const fr = await page.locator('#st').boundingBox();
  const scale = fr.width / (await page.locator('#st').evaluate((el) => el.offsetWidth));
  await page.mouse.click(fr.x + fx * scale, fr.y + fy * scale);
}
async function saveWindow(back = 0) {      // back: seconds before now (at the end of a run the clock stops there)
  await pick(Math.max(6, (await now()) - back)); await sleep(200);
  await tap('st', ST().getByRole('button', { name: /שמרו מדידה/ }).first(), 700);
}

/* ---------------------------------------------------------------- helpers for the chapters */
const TOUR = process.env.TOUR ? JSON.parse(fs.readFileSync(process.env.TOUR, 'utf8')) : {};
const has = async (f, sel) => (await loc(f, sel).count()) > 0;
// A step that depends on timing or on data: a miss is reported (SOFT) and the chapter goes on.
async function soft(name, fn) { try { await fn(); } catch (e) { console.error('SOFT', name, e.message.split('\n')[0]); } }
const card_ = (name) => TE().locator('.t-card', { hasText: name });
async function openJournal(name) {
  await tap('te', card_(name).locator('button:has-text("פתח יומן")'), 1400);
  await TE().locator('.t-drawer').waitFor({ timeout: 10000 });
}
async function closeJournal() { await tap('te', '.t-drawer .x.big', 700); }
// The station setup: write what each display shows (the expected value), one off when `wrong` is its index.
async function fillSetup(wrong = -1) {
  const rows = ST().locator('.wb-setup li');
  const n = await rows.count();
  for (let i = 0; i < n; i++) {
    const want = (await rows.nth(i).innerText()).match(/צריך להראות: (?:≈ )?(-?[\d.]+)/)[1];
    await ST().locator('.wb-setup-in input').nth(i).fill('');
    await type('st', ST().locator('.wb-setup-in input').nth(i), i === wrong ? String(Number(want) + 300) : want, 60);
  }
}
async function prepTo(title) {           // the prep wizard up to the preview of one exercise
  await go('te', '/teacher/prep');
  await TE().locator(`.prep-row .chip-btn:has-text("${CLASS}")`).first().click();
  await TE().locator('.prep-nav .primary').click(); await sleep(700);
  await TE().locator(`button.picker-item:has-text("${title}")`).first().click();
  await TE().locator('.prep-nav .primary').click(); await sleep(1000);
}

/* ================================================================ chapters */
(async () => {
  await chapter('01-intro', async () => {
    await mode('teacher');
    await card('פרק 1', 'היכרות עם המערכת', 'מה המערכת עושה, מי משתמש בה, ואיך נכנסים');
    await go('te', '/');
    await say('מה זה מנטור מעבדה', 'מנטור מעבדה מלווה קבוצות תלמידים בניסוי חקר בעמדת מעבדה: בוחרים מה למדוד, מודדים, מציעים הסברים, בודקים אותם בפעולה ומסיקים מסקנה עם מספרים.');
    await say('שני מסכים', 'לתלמידים יש טאבלט בכל עמדה. למורה יש מסך שבו רואים את כל הקבוצות בזמן אמת, ומשם מכינים שיעורים, עוקבים, עוזרים ומאשרים ציונים.', { ring: ['te', '.picker-list'] });
    await say('בלי תשובות מוכנות', 'המנטור שואל שאלות ונותן רמזים, אבל לא מגלה את התשובה. הקבוצה מתקדמת לשלב הבא רק כשיש לה ראיות מהמדידות, ולא בלחיצה על "הבא".');
    await go('te', '/teacher/login');
    await say('כניסת מורים', 'כל מורה נכנס/ת עם שם משתמש וסיסמה. תלמידים לא צריכים סיסמה: הם מצטרפים לשיעור עם קוד בן שש ספרות.', { ring: ['te', '.join-box'] });
    await type('te', '#u', 'rita', 90);
    await type('te', '#p', 'demo-password', 35);
    await tap('te', 'button[type=submit]', 1500);
    await say('הלשוניות', 'היום: השיעור החי. הכנת שיעור: אשף בשישה צעדים. כיתות ותלמידים: התקדמות לאורך זמן. עמדות: הבקרים המחוברים. תוכן: מחולל ניסויים. משתמשים: לרכז/ת.', { ring: ['te', '.t-tabs'] });
    await soft('home lists', async () => {
      await say('השיעורים שלי', 'במסך הבית: שיעורים מתוכננים, שיעורים חיים ושיעורים שהסתיימו. לחיצה על שיעור פותחת אותו. מתחת: ספריית הניסויים, עם פתיחה מהירה.', { ring: ['te', '.chip-btn:has-text("הסתיימו")'] });
      await say('ספריית הניסויים', 'כל ניסוי מסומן בסוג החקירה שלו, במשך המשוער ובמקור הנתונים: סימולציה, הקלטה של הרצה אמיתית, או עמדה חיה.', { ring: ['te', 'button.picker-item'] });
    });
  });

  await chapter('02-prep', async () => {
    await mode('teacher');
    await card('פרק 2', 'הכנת שיעור', 'שישה צעדים: כיתה ועמדות, ניסוי, תצוגה מקדימה, הגדרה ובטיחות, מה פעיל בשיעור, עזרה וציון');
    await go('te', '/teacher/prep');
    await say('הצעדים', 'למעלה ששת הצעדים של האשף. צעד שהושלם מסומן ב־✓, ואפשר לחזור אליו בכל רגע.', { ring: ['te', '.stepper'] });
    await say('1 · כיתה ועמדות', 'בוחרים כיתה מרשימת הכיתות, מועד ומספר קבוצות. רשימת התלמידים של הכיתה תופיע בטאבלט, וכל תלמיד יסמן את שמו.', { ring: ['te', '.prep-row'] });
    await tap('te', `.prep-row .chip-btn:has-text("${CLASS}")`, 500);
    await tap('te', '.prep-nav .primary', 900);
    await say('2 · רמת הכיתה', 'רמת הכיתה קובעת את העזרים, את המילון ואת הניסוח של המנטור. ניסוי שדורש מושגים שעוד לא נלמדו ברמה הזו מסומן.', { ring: ['te', '.chip-btn.sel'] });
    await say('2 · בחירת ניסוי', 'כל ניסוי בספרייה מציין את סוג החקירה (התערבות, אפיון קשר, תקלה בעמדה, תקלת מדידה, השוואה לערך ייחוס, השוואה בין הרצות), את המשך ואת מקור הנתונים.', { ring: ['te', '.picker-list'] });
    await tap('te', 'button.picker-item:has-text("ניסוי ראשון")', 500);
    await tap('te', '.prep-nav .primary', 1000);
    await say('3 · תצוגה מקדימה', 'המשימה כפי שהתלמידים יראו אותה, ושלבי הניסוי לפי הסדר, עם מה שהקבוצה עושה בכל שלב.', { ring: ['te', '.pv-inq'] });
    await soft('preview 0', () => say('שלבי הניסוי', 'השלבים לפי הסדר. בניסוי עם שינוי מתוזמן מופיע גם מה משתנה בהרצה ומתי, למורה בלבד. את המפתח מציגים רק בלחיצה.', { ring: ['te', '.pv-phases'] }));
    await soft('preview 1', () => say('בדיקת מוכנות', 'חמש בדיקות שהמערכת מריצה לפני השיעור: מקור הנתונים, גרפים ריקים, תחזית פתוחה, שלב ראשון, וכל האותות הנדרשים קיימים.', { ring: ['te', '.pv-ready'] }));
    await soft('preview 2', () => say('רמזים ויכולות', 'שלושת הרמזים לפי הסדר, וארבע יכולות החקר שהציון בנוי מהן. כל רמז הוא שאלה, לא תשובה.', { ring: ['te', 'text=רמזים, לפי הסדר'] }));
    await soft('preview 3', () => say('דף הכנה להדפסה', 'דף הכנה למורה: המשימה, השלבים, הערכים הצפויים והטעויות הנפוצות, להדפסה לפני השיעור.', { ring: ['te', 'a:has-text("דף הכנה למורה")'] }));
    await tap('te', '.prep-nav .primary', 1000);
    await say('4 · מהירות ההרצה', 'בסימולציה אפשר להריץ בזמן אמת, פי 2 או פי 4. בשיעור קצר מריצים מהר יותר.', { ring: ['te', '.chip-btn:has-text("זמן אמת")'] });
    await say('4 · עזרים לפי רמה', 'בנק רעיונות להסברים, טווח קבלה ממולא, פתיחי משפט והצעת חלון יציב. מה שמסומן הוא ברירת המחדל של הרמה. אפשר לשנות לכל הכיתה, ובשיעור לכל קבוצה.', { ring: ['te', 'label.prep-check'] });
    await tap('te', 'label.prep-check:has-text("עברתי על ההגדרה")', 500);
    await say('4 · אישור הגדרה ובטיחות', 'בלי הסימון הזה אי אפשר להמשיך: המורה מאשר/ת שעבר/ה על ההגדרה ועל הבטיחות של העמדה.', { ring: ['te', 'label.prep-check:has-text("עברתי על ההגדרה")'] });
    await tap('te', '.prep-nav .primary', 1000);
    await say('5 · מה פעיל בשיעור', 'כל עזר אפשר להדליק או לכבות לשיעור הזה. הם מחולקים לשלוש קבוצות: מה הקבוצה רואה בטאבלט, עזרה מהמנטור, ובטיחות ותפעול.', { ring: ['te', '.prep-mods'] });
    await say('בטאבלט', 'אותיות גדולות, מונחים מהמילון שמסומנים בקו (לחיצה מציגה הסבר), תצוגה פשוטה לכל הקבוצות, ותפקידים בזוג: מפעיל/ה ומתעד/ת שמתחלפים לפני האימות.', { ring: ['te', 'label.prep-mod:has-text("תפקידים בזוג")'] });
    await say('עזרה מהמנטור', '"למה המנטור שואל את זה", שאלה פתוחה למנטור, השהיה של 45 שניות בין רמזים, וכפתור "צריכים את המורה".', { ring: ['te', 'label.prep-mod:has-text("שאלה פתוחה")'] });
    await say('תמיד פעיל', 'דיווח על בעיה בעמדה, וזיהוי של מצוקה, סכנה ושפה פוגענית, תמיד פעילים ולא ניתנים לכיבוי.', { ring: ['te', 'label.prep-mod.locked'] });
    await tap('te', 'label.prep-mod:has-text("תדריך בטיחות")', 600);
    await say('תדריך בטיחות', 'כל קבוצה קוראת את כללי הבטיחות של העמדה ומאשרת לפני שמתחילים. בעמדה חיה זה פועל מעצמו. כאן הדלקנו אותו גם בסימולציה.', { ring: ['te', 'label.prep-mod:has-text("תדריך בטיחות")'] });
    await tap('te', 'label.prep-mod:has-text("בדיקת עמדה")', 600);
    await say('הכנת העמדה', 'התלמידים מכינים את העמדה בעצמם וכותבים מה מראה כל צג. המורה בודק/ת ומאשר/ת, ורק אז ההרצה מתחילה.', { ring: ['te', 'label.prep-mod:has-text("בדיקת עמדה")'] });
    await tap('te', '.prep-nav .primary', 1000);
    await say('6 · רמזים', 'כמה רמזים כל קבוצה יכולה לבקש: בלי רמזים, 1, 2 או 3.', { ring: ['te', '.chip-btn:has-text("3 (ברירת מחדל)")'] });
    await say('6 · ניכוי', 'אפשר להוריד נקודה על כל רמז שהקבוצה ביקשה, או לא לנכות בכלל. רמז שהמורה שלח/ה ביוזמתו/ה לא מנוכה.', { ring: ['te', '.chip-btn:has-text("ללא ניכוי")'] });
    await say('פתיחה או שמירה', 'פותחים את השיעור עכשיו, או שומרים אותו כשיעור מתוכנן. לשיעור מתוכנן אי אפשר להצטרף עד שהמורה פותח/ת אותו.', { ring: ['te', 'button:has-text("שמירה לשיעור מתוכנן")'] });
    await tap('te', 'text=פתיחת השיעור עכשיו', 1800);
    shared.code = (await TE().textContent('.t-code-n')).trim();
    shared.lesson = new URL(TE().url()).pathname;
    await say('השיעור פתוח', 'המערכת יצרה קוד בן שש ספרות וקישור. הקבוצות מקלידות את הקוד בטאבלט, או סורקות את הקישור.', { ring: ['te', '.t-code-n'] });
  });

  await chapter('03-join', async () => {
    await mode('split');
    await card('פרק 3', 'קבוצה מצטרפת ומכינה את העמדה', 'הצטרפות, תדריך בטיחות, הכנת העמדה ואישור המורה. משמאל: מה המורה רואה באותו זמן');
    await go('te', shared.lesson);
    await go('st', `/join?code=${shared.code}`);
    await say('הצטרפות', 'בטאבלט מקלידים את קוד השיעור ואת שם הקבוצה, וכל תלמיד מסמן את השם שלו מרשימת הכיתה.', { ring: ['st', '.join-box'] });
    await type('st', '#label', 'קבוצה א');
    for (const n of ['נועה כ.', 'עומר ל.']) await tap('st', `.join-members button:has-text("${n}")`, 300);
    await say('שם תפוס', 'שם שכבר יש בשיעור מקבל שאלה: "להמשיך מאיפה שעצרתם?". כך קבוצה שעברה לטאבלט אחר ממשיכה את העבודה שלה.');
    await tap('st', 'button:has-text("הצטרפו")', 1800);
    shared.station = new URL(ST().url()).pathname;
    await say('תדריך בטיחות', 'כללי הבטיחות של העמדה, וליד כל כלל: למה הוא חשוב. הכללים לקוחים מנתוני העמדה, לא מהקוד.', { ring: ['st', '.wb-brief'] });
    await tap('st', 'button:has-text("קראנו והבנו")', 1200);
    await say('המורה רואה', 'בכרטיס הקבוצה ובחלונית שלה כתוב אם התדריך אושר.', { ring: ['te', '.t-card'] });
    await say('הכנת העמדה', 'עכשיו הקבוצה מכינה את העמדה: בכל שורה כתוב איזה צג לבדוק, מה הוא צריך להראות, והסבר קצר איפה למצוא את המספר.', { ring: ['st', '.wb-setup'] });
    await fillSetup(1);
    await say('תואם או לא', 'ליד כל ערך שהקבוצה כתבה מופיע מיד "תואם" או "לא תואם, בדקו את ההגדרה". אפשר לשלוח גם כשמשהו לא תואם.', { ring: ['st', '.wb-setup-in >> nth=1'] });
    await tap('st', 'button:has-text("העמדה מוכנה")', 1500);
    await say('מחכים למורה', 'אחרי השליחה הטאבלט מבקש לא לשנות דבר בעמדה, עד שהמורה מגיע/ה ומאשר/ת.', { ring: ['st', '.wb-setup'] });
    await say('התראה למורה', 'אצל המורה: "העמדה מוכנה לאישור", עם הקריאות שלא תואמות.', { ring: ['te', '.t-card'] });
    await openJournal('קבוצה א');
    await say('בדיקה בעמדה', 'בחלונית הקבוצה: מה כל צג הראה מול מה שצריך. שורה שלא תואמת מסומנת באדום.', { ring: ['te', '.t-station'] });
    await type('te', '.t-station input', 'מהירות הציר רחוקה מדי. בדקו את הבלם', 30);
    await tap('te', '.t-station button:has-text("להחזיר לקבוצה")', 1500);
    await say('הוחזר לקבוצה', 'הקבוצה מקבלת את מה שצריך לתקן, ומתקנת.', { ring: ['st', '.wb-setup .note'] });
    await fillSetup(-1);
    await tap('st', 'button:has-text("העמדה מוכנה")', 2000);
    await tap('te', '.t-station button:has-text("בדקתי בעמדה")', 1500);
    await closeJournal();
    await say('העמדה אושרה', 'רק אחרי אישור המורה ההרצה מתחילה, והקבוצה עוברת למשימה.', { ring: ['st', '.wb-steps'] });
  });

  await chapter('04-tablet', async () => {
    await mode('split');
    await card('פרק 4', 'הטאבלט: המסך של הקבוצה', 'מה יש בכל חלק של המסך, בחירת אותות, עזרה, ומדידת בסיס');
    await go('te', shared.lesson); await go('st', shared.station); await sleep(1200);
    await say('שלבי הניסוי', 'למעלה: שלבי הניסוי. השלב הנוכחי מודגש, שלב שהושלם מסומן ב־✓. אי אפשר לדלג קדימה.', { ring: ['st', '.wb-steps'] });
    await say('מקור ושעון', 'התג אומר מאיפה הנתונים: סימולציה, הקלטה או עמדה חיה. ליד התג: מספר ההרצה, השנייה בהרצה, והאם הטאבלט מחובר.', { ring: ['st', '.wb-top'] });
    await say('המנטור', 'בצד: מה המנטור שואל עכשיו. מתחת לשאלה: "למה המנטור שואל את זה?", רמז, ושאלה פתוחה.', { ring: ['st', '.wb-side'] });
    await tap('st', '.s2-why-btn', 900);
    await say('למה שואלים', 'הסבר קצר: מה השאלה הזו מלמדת. כך התלמידים מבינים את הדרך, לא רק את הצעד.', { ring: ['st', '.wb-side'] });
    await say('המשימה', 'השלב הראשון: לבחור אילו אותות למדוד, ולכתוב למה. אות חובה מסומן, ואות שלא הוקלט מסומן "לא בהקלטה".', { ring: ['st', '.wb-step-panel'] });
    for (const n of ['תדר בפועל', 'זרם מנוע', 'דרגת עומס', 'מהירות ציר']) await tap('st', ST().getByRole('button', { name: n, exact: true }), 250);
    await type('st', '.wb-field textarea', 'נשווה את התדר ואת דרגת העומס כדי לדעת מה גרם לשינוי בזרם', 25);
    await say('מה חסר כדי להמשיך', 'בצד: רשימת "כדי להמשיך". כל תנאי שמתמלא מסומן, והכפתור נפתח רק כשהכול מוכן.', { ring: ['st', '.wb-needs'] });
    await tap('st', ST().getByRole('button', { name: 'התחילו את הניסוי' }), 1500);
    await say('כרטיסים', 'לכל אות שנבחר יש כרטיס עם הערך העכשווי. כרטיס של הוראה למכשיר, כמו "תדר מבוקש", מסומן "הוראה", כדי לא להתבלבל עם מדידה.', { ring: ['st', '.wb-cards'] });
    await untilSecond(12);
    await say('גרפים חיים', 'הגרפים מתעדכנים בזמן ההרצה, על אותו ציר זמן. סימונים על הגרף מראים מה נשמר ומתי קרה משהו.', { ring: ['st', '.wb-graph-stack'] });
    await pick(await now()); await sleep(300);
    await say('בחירת חלון', 'לחיצה על הגרף בוחרת חלון של כמה שניות. המערכת בודקת אם הוא יציב, ומציעה להזיז אם לא.', { ring: ['st', '.wb-graph-stack'] });
    for (let k = 0; k < 8 && !(await ST().locator('.wb-table tbody tr').count()); k++) { await saveWindow((k % 4) * 3); await sleep(1500); }
    await say('מדידת בסיס', 'החלון נשמר בטבלה: ממוצע, פיזור ויחידות לכל אות. זו נקודת ההשוואה של כל הניסוי.', { ring: ['st', '.wb-table'] });
    await say('יומן אירועים', 'כל מה שקרה בעמדה בזמן ההרצה, עם השנייה שבה קרה.', { ring: ['st', '.wb-log'] });
    await tap('st', ST().getByRole('button', { name: /^רמז · נשארו/ }), 900);
    await say('רמז', 'רמז הוא שאלה שמכוונת. אחרי רמז יש השהיה קצרה, כדי שהקבוצה תנסה קודם בעצמה. מספר הרמזים מוגבל.', { ring: ['st', '.wb-side'] });
    await type('st', '.wb-ask-in', 'מה זה חלון יציב?', 50);
    await tap('st', ST().getByRole('button', { name: 'שאלו', exact: true }), 1200);
    await say('שאלה למנטור', 'שאלה על מושג נענית מהמילון, ברמה של הכיתה. המנטור לא עונה על שאלות שהתשובה שלהן היא התשובה של הניסוי.', { ring: ['st', '.wb-chat'] });
    await soft('glossary', async () => {
      await tap('st', '.term-b', 900);
      await say('מונח מסומן', 'מילה מהמילון מסומנת בקו. לחיצה עליה מציגה הסבר קצר.', { ring: ['st', '.term-w'] });
      await tap('st', '.term-b', 400);
    });
    await tap('st', '.hand-btn', 1500);
    await say('צריכים את המורה', 'הקבוצה מרימה יד. אצל המורה הקבוצה עולה לראש הרשימה, עם כמה זמן היא מחכה.', { ring: ['te', '.t-attention'] });
    await soft('hand done', () => tap('te', TE().getByRole('button', { name: 'טיפלתי' }).first(), 1000));
    await tap('st', '.problem-btn', 800);
    await say('בעיה בעמדה', 'שלוש אפשרויות: סכנה (ריח, עשן, רעש), הטאבלט לא עובד, או משהו אחר. סכנה עוצרת את ההרצה ומקפיצה למורה התראה דחופה.', { ring: ['st', '.wb-problem'] });
    await tap('st', '.wb-problem button:has-text("ביטול")', 500);
    await tap('st', 'button[aria-pressed]:has-text("אותיות")', 1000);
    await say('אותיות גדולות', 'כפתור שמגדיל את כל הטקסט במסך. לחיצה נוספת מחזירה.');
    await tap('st', 'button[aria-pressed]:has-text("אותיות")', 800);
  });

  await chapter('05-inquiry', async () => {
    await mode('split');
    await card('פרק 5', 'חקר עד מסקנה', 'תחזית, זיהוי שינוי, הסברים, תכנון בדיקה, החלפת תפקידים, אימות, מסקנה, שאלת העברה וסיכום');
    await go('te', shared.lesson); await go('st', shared.station); await sleep(1200);
    await say('תחזית', 'לפני שמשהו משתנה, הקבוצה כותבת מה היא מצפה שיקרה. התחזית תוצג שוב בסוף, מול מה שקרה.', { ring: ['st', '.wb-step-panel'] });
    await type('st', '.wb-step-panel textarea', 'אם דרגת העומס תעלה, אנחנו מצפים שהזרם יעלה והתדר יישאר', 25);
    await tap('st', ST().getByRole('button', { name: 'שמרו תחזית' }), 900);
    const t0 = await now(); await untilSecond(t0 + 5);
    await saveWindow();
    await say('חלון לא יציב', 'אם הערכים עוד זזים, המדידה נדחית, והמסך כותב למה. הקבוצה מחכה ומנסה שוב. המורה רואה כל ניסיון כזה ביומן.', { ring: ['st', '.wb-main'] });
    for (let k = 0; k < 15 && !(await ST().locator('.wb-hyp').count()); k++) { await sleep(1000); await saveWindow((k % 4) * 3); }
    await say('הסברים', 'לפחות שני הסברים אפשריים, ולכל אחד: מה נמצא אם הוא נכון. בוחרים הסבר מוביל. ברמות נמוכות יש בנק רעיונות.', { ring: ['st', '.wb-hyp'] });
    const tas = ST().locator('.wb-hyp textarea');
    await type('st', tas.nth(0), 'דרגת העומס עלתה', 30); await type('st', tas.nth(1), 'ביומן נראה שינוי של דרגת העומס, והתדר בפועל יישאר', 20);
    await type('st', tas.nth(2), 'התדר ירד', 30); await type('st', tas.nth(3), 'בגרף התדר בפועל נראה ירידה', 20);
    await ST().locator('.wb-radio input').first().check();
    await tap('st', ST().getByRole('button', { name: 'שמרו את ההסברים' }), 1000);
    await say('תכנון בדיקה', 'פעולה אחת שמשנים, מה נשאר קבוע, איזה אות יכריע ובאיזה טווח, ומה ישנה את דעתנו.', { ring: ['st', '.wb-fs'] });
    await tap('st', ST().getByRole('button', { name: 'L1', exact: true }), 300);
    await tap('st', ST().getByRole('button', { name: 'תדר בפועל', exact: true }), 300);
    await ST().locator('.wb-fs select').selectOption({ label: 'זרם מנוע' });
    await ST().locator('.wb-fs input[type=number]').last().fill('0.05');
    await type('st', '.wb-fs textarea', 'אם הזרם יישאר גבוה גם אחרי החזרת העומס', 25);
    await tap('st', ST().getByRole('button', { name: 'הציגו כרטיס קבלה' }), 1000);
    await say('כרטיס קבלה', 'לפני שהבדיקה רצה, הקבוצה רואה במשפט אחד מה היא בודקת ומה ייחשב הצלחה, ומאשרת. בדיקה שמשנה שני דברים יחד נדחית, עם הסבר.', { ring: ['st', '.wb-step-panel'] });
    await tap('st', ST().getByRole('button', { name: 'אשרו בדיקה' }), 800);
    await ST().locator('.wb-swap').waitFor({ timeout: 10000 });
    await say('מחליפים תפקידים', 'אחד מפעיל/ה את המסך והשני מתעד/ת. השמות כתובים למעלה. לפני מדידת האימות מתחלפים, והמדידה נפתחת רק אחרי ההחלפה.', { ring: ['st', '.wb-swap'] });
    await tap('st', ST().getByRole('button', { name: 'החלפנו תפקידים' }), 900);
    const t1 = await now(); await untilSecond(t1 + 10);
    for (let k = 0; k < 30 && !(await ST().getByRole('button', { name: 'שמרו מסקנה' }).count()); k++) { await saveWindow((k % 4) * 3); await sleep(1800); }
    await say('אימות', 'המדידה אחרי הבדיקה נשווית לתחזית ולטווח שהקבוצה קבעה. אם היא לא תואמת: בדיקה נוספת, או חזרה לעדכן את ההסבר.', { ring: ['st', '.wb-step-panel'] });
    await say('חזרה לרגע שמור', 'בטבלה, ליד כל מדידה, החץ ↩ מחזיר את הגרפים והכרטיסים לרגע שבו היא נשמרה.', { ring: ['st', '.wb-table'] });
    await type('st', '.wb-step-panel textarea', 'בתדר 35 הרץ הזרם עלה מ־0.73 אמפר ל־0.94 אמפר כשדרגת העומס עלתה, וכשהחזרנו את העומס הוא חזר ל־0.73 אמפר', 12);
    for (const n of ['בסיס', 'אחרי השינוי', 'אימות']) await tap('st', ST().locator('.wb-step-panel .s2-cite', { hasText: n }), 200);
    await say('מסקנה עם מספרים', 'מסקנה צריכה מספרים עם יחידות, והצבעה על השורות בטבלה שעליהן היא נשענת. מסקנה בלי מספרים לא מתקבלת.', { ring: ['st', '.wb-step-panel'] });
    await tap('st', ST().getByRole('button', { name: 'שמרו מסקנה' }), 900);
    await say('שאלת העברה', 'שאלה אחת על מצב אחר, כדי לבדוק שהעיקרון הובן. תשובה בלי נימוק לא מתקבלת, ואחרי שני ניסיונות המורה מקבל/ת התראה.', { ring: ['st', '.wb-step-panel'] });
    await type('st', '.wb-step-panel textarea', 'נשנה רק דבר אחד בכל פעם ונשאיר את השני קבוע, ונשווה חלונות יציבים לבסיס', 15);
    await tap('st', ST().getByRole('button', { name: 'שלחו תשובה' }), 1400);
    await say('סיכום אישי', 'בסוף: התחזית שהקבוצה כתבה מול מה שקרה, מה היא עשתה טוב, מה לשפר, ושאלה למחשבה. הציון מוצג רק אם המורה בוחר/ת להציג אותו.', { ring: ['st', '.wb-ended'] });
  });

  await chapter('06-teacher', async () => {
    await mode('teacher');
    await card('פרק 6', 'המורה בזמן השיעור', 'כלי השיעור, כרטיס קבוצה, יומן, מראה, ניהול קבוצות, יכולות וציון, מקרן וסיום שיעור');
    const roster = (await api('GET', `/join/${shared.code}`)).roster;
    await api('POST', '/join', { code: shared.code, label: 'קבוצה ב', members: roster.filter((r) => r.name === 'דנה ש.').map((r) => r.id) }, 'b1');
    await api('POST', '/join', { code: shared.code, label: 'קבוצה ב', members: [], resume: true }, 'b2');
    await go('te', shared.lesson); await sleep(1500);
    await say('ראש השיעור', 'הקוד, הקישור והזמן שעבר. מתחת: הכלים של השיעור כולו.', { ring: ['te', '.t-code-n'] });
    await say('רמת הכיתה', 'אפשר לשנות את הרמה באמצע השיעור. הכרטיסים, המילון והניסוח של המנטור עוברים לרמה החדשה מהמשפט הבא.', { ring: ['te', '.t-level-sel'] });
    await tap('te', 'button:has-text("מצב מקרן")', 1500);
    await say('מצב מקרן', 'מסך להקרנה לכיתה: קוד ההצטרפות וההתקדמות של הקבוצות, בלי שמות ובלי תשובות. אפשר לשלוח לכאן הסבר של קבוצה לדיון בכיתה.');
    await tap('te', 'button:has-text("יציאה ממצב מקרן")', 800);
    await say('השהה את כולם', 'עוצר את ההרצה בכל הטאבלטים, למשל להסבר לכל הכיתה. "המשך לכולם" ממשיך.', { ring: ['te', 'button:has-text("השהה את כולם")'] });
    await say('עוד 5 דקות', 'הודעה לכל הטאבלטים שנשארו חמש דקות.', { ring: ['te', 'button:has-text("עוד 5 דקות")'] });
    await say('מה התלמידים רואים בסוף', 'בוחרים מה מופיע בסיכום של הקבוצה אחרי אישור הציון: ההערה, הציון וההערה, או כלום.', { ring: ['te', 'label.t-pace:has-text("התלמידים רואים")'] });
    await tap('te', 'button:has-text("פתק למורה")', 900);
    await say('פתק למורה', 'פתק למורה מחליף/ה או לשיעור הבא: מה קרה, מה לא הספיקו, ממה להיזהר.');
    await tap('te', 'button:has-text("פתק למורה")', 600);
    await say('התראות', 'כל מה שדורש תשומת לב: יד מורמת, בעיה בעמדה, קבוצה תקועה בשלב, עמדה שמחכה לאישור, מעבר לטאבלט אחר, ופניות של מצוקה או סכנה.', { ring: ['te', '.t-alert'] });
    await say('עברו לטאבלט אחר', 'כאן: קבוצה ב המשיכה בטאבלט אחר, והטאבלט הקודם נותק. בודקים שזו אותה קבוצה ומסמנים "בדקתי".', { ring: ['te', '.t-alert'] });
    await soft('moved', () => tap('te', '.t-alert button:has-text("בדקתי")', 1000));
    await say('כרטיס קבוצה', 'בכל כרטיס: השלב, כמה זמן הקבוצה בו, ההסבר המוביל, כמה רמזים קיבלה, ותפיסות שגויות שזוהו.', { ring: ['te', card_('קבוצה ב')] });
    await tap('te', card_('קבוצה ב').locator('button:has-text("שליחת רמז")'), 900);
    await say('שליחת רמז', 'הרמז הבא בסולם מוצג מראש. אפשר לשלוח אותו, או לכתוב רמז במילים שלכם.', { ring: ['te', '.t-hint-panel'] });
    await tap('te', '.t-hint-panel button:has-text("שליחה")', 900);
    await tap('te', card_('קבוצה ב').locator('button:has-text("הודעה")'), 700);
    await type('te', '.t-hint-panel textarea', 'בדקו שבחרתם גם את דרגת העומס', 30);
    await say('הודעה', 'הודעה לקבוצה מופיעה בטאבלט אצל המנטור, ולא נספרת כרמז.', { ring: ['te', '.t-hint-panel'] });
    await tap('te', '.t-hint-panel button:has-text("שליחה")', 900);
    await tap('te', card_('קבוצה ב').locator('button:has-text("עצרו והסבירו")'), 900);
    await say('עצרו והסבירו', 'ההרצה של הקבוצה נעצרת, והטאבלט מבקש מהם להסביר למורה מה עשו ולמה. "המשך" ממשיך.', { ring: ['te', card_('קבוצה ב')] });
    await tap('te', card_('קבוצה ב').locator('button:has-text("המשך")'), 800);
    await openJournal('קבוצה ב');
    await tap('te', '.t-mirror-btn', 2200);
    await say('מה הקבוצה רואה', 'המראה מציגה את מסך הקבוצה כמו שהוא עכשיו, לצפייה בלבד, ומתעדכנת כל שנייה.', { ring: ['te', '.t-mirror'] });
    await tap('te', '[aria-label="סגירת המראה"]', 700);
    await say('התשובה המצופה', 'המפתח מוסתר, ונפתח רק בלחיצה: כדי שלא יופיע בטעות כשמסתכלים על המסך ליד תלמידים.', { ring: ['te', '.t-key'] });
    await say('פעולות', 'עצירה, אישור של שלב שמחכה למורה, והפעלה של אירוע בעמדה בניסויים שבהם המורה מפעיל/ה את השינוי.', { ring: ['te', '.t-card-actions'] });
    await soft('scaf', () => say('עזרים לקבוצה', 'עזרים לקבוצה הזו בלבד: להדליק לקבוצה שמתקשה, לכבות לקבוצה חזקה.', { ring: ['te', '.t-scaf'] }));
    await soft('scen', () => say('תרחיש בדיקה נוסף', 'כשבדיקה לא אישרה את התחזית בתנאים תקינים, המורה יכול/ה לפתוח תרחיש נוסף, למשל אותה בדיקה בתדר אחר. מה שנמדד נשמר.', { ring: ['te', '.t-scen'] }));
    await say('סיום עם מידע חסר', 'אם אי אפשר להכריע בזמן השיעור, מסיימים את התרגיל וכותבים מה חסר. גם זו תוצאה של חקר.', { ring: ['te', 'summary:has-text("לסיים את התרגיל עם מידע חסר")'] });
    await tap('te', 'summary:has-text("הקבוצה:")', 900);
    await say('ניהול הקבוצה', 'שינוי שם (בלי שתי קבוצות באותו שם), תיקון חברי הקבוצה מרשימת הכיתה, ואיחוד של שני כרטיסים של אותה קבוצה. באיחוד עוברים החברים בלבד.', { ring: ['te', '.t-group'] });
    await say('תצוגה פשוטה ופתק', 'תצוגה פשוטה מגדילה את האותיות בטאבלט של הקבוצה. פתק על הקבוצה לא משנה את הציון, ומופיע בדוח של כל תלמיד בה.', { ring: ['te', '.t-group textarea'] });
    await say('יומן הקבוצה', 'כל מה שקרה על ציר זמן. מסננים לפי התלמידים, המנטור, המורה, העמדה, או ניסיונות ותיקונים בלבד.', { ring: ['te', '.t-drawer'] });
    await closeJournal();
    await openJournal('קבוצה א');
    await tap('te', '.t-drawer button:has-text("ניסיונות ותיקונים")', 900);
    await say('ניסיונות ותיקונים', 'רק המדידות וההצעות שנדחו ואיך הקבוצה תיקנה אותן. זה המקום לראות איך הקבוצה חשבה.', { ring: ['te', '.t-drawer'] });
    await say('יכולות', 'ארבע יכולות חקר, 0 עד 2 בכל אחת. המערכת מציעה ציון עם נימוק מהיומן, והמורה מחליט/ה. שינוי של הצעה דורש הערה קצרה.', { ring: ['te', '.t-sc >> nth=0'] });
    await soft('assist', async () => {
      await tap('te', '.t-drawer button:has-text("הצגת הערכה")', 1800);
      await say('עוזר הערכה', 'עוזר ההערכה קורא את כל העבודה של הקבוצה ומציע הערכה מנומקת. בלי שמות של תלמידים. ההחלטה נשארת אצל המורה.', { ring: ['te', '.t-drawer'] });
    });
    await tap('te', '.t-drawer button:has-text("אישור הציון")', 1200);
    await say('אישור ונעילה', 'אחרי אישור הציון מופיע לקבוצה, לפי מה שנבחר. אפשר גם לנעול ציון, כדי שלא ישתנה.', { ring: ['te', '.t-drawer'] });
    await closeJournal();
    await tap('te', 'summary:has-text("ייצוא ציונים")', 700);
    await say('ייצוא', 'קובץ לפי תלמיד, שורה לכל תלמיד ומוכן ליומן הציונים, או לפי קבוצה עם כל ההיבטים וההערות.', { ring: ['te', '.t-exp-pop'] });
    await tap('te', 'summary:has-text("ייצוא ציונים")', 400);
    await tap('te', 'button.t-end', 900);
    await say('סיום שיעור', 'אפשר לסיים כשקבוצות עוד עובדות: הן יסיימו את התרגיל, או ייעצרו מיד. שיעור שלא נסגר נסגר מעצמו אחרי זמן.', { ring: ['te', '.s2-modal'] });
    await tap('te', '.s2-modal button.primary', 1500);
    await say('אחרי השיעור', 'השיעור עובר ל"הסתיימו". אפשר לחזור אליו, לאשר ציונים ולייצא גם אחרי שנסגר.');
  });

  await chapter('07-types', async () => {
    await mode('split');
    await card('פרק 7', 'סוגי הניסויים', 'שישה סוגי חקירה, ניסויים מהקלטה, וקבוצה שהבדיקה שלה לא אישרה את ההסבר. משמאל: התצוגה המקדימה של המורה. מימין: מסך של קבוצה באותו ניסוי');
    const show = async (xid, title, kicker, lines) => {
      const g = TOUR[xid];
      if (!g) { console.error('SOFT tour missing', xid); return; }
      await prepTo(title);
      await go('st', `/teacher/mirror/${g.flow}`); await sleep(1500);
      await say(kicker, lines[0], { ring: ['te', '.pv-inq'] });
      await say(kicker, lines[1], { ring: ['st', '.wb-steps'] });
      await say(kicker, lines[2], { ring: ['st', '.wb-step-panel'] });
    };
    await say('איך מציגים', 'בכל ניסוי: משמאל התצוגה המקדימה בהכנת השיעור, ומימין המראה של קבוצה שכבר עבדה עליו עד השלב המיוחד שלו.');
    await show('EXP-3', 'ניסוי שלישי', 'תקלה בעמדה', [
      'משהו בעמדה עצמה התקלקל, וכאן המורה מפעיל/ה את התקלה מהמסך שלו/ה ("הפעלה").',
      'השלבים: מה נשווה, מדידת בסיס, מה קרה קודם, השערה, מקור עצמאי, השוואה ומסקנה.',
      'הבדיקה: משווים את אותו ערוץ באותו רגע למקור מדידה עצמאי, וכותבים מראש מה יראו אם התקלה אמיתית.']);
    await show('EXP-4', 'ניסוי רביעי', 'תקלת מדידה', [
      'הערך על המסך השתנה, אבל אולי רק החיישן טועה. צריך להבחין בין שינוי אמיתי לשינוי בדיווח.',
      'השלבים דומים לתקלה בעמדה: בסיס, רגע השינוי, השערה ובדיקה מול מקור אחר.',
      'אם מקור עצמאי לא רואה את השינוי, החיישן הוא שהשתנה, לא המנוע.']);
    await show('EXP-1b', 'הניסוי המשלים', 'אפיון קשר', [
      'לא מחפשים סיבה לשינוי אלא קשר: איך גודל אחד משתנה כשמשנים גודל אחר.',
      'הקבוצה בוחרת צורה צפויה לגרף לפני המדידה.',
      'הבדיקה: סדרה של נקודות, מדידה יציבה בכל ערך, ושרטוט שמשווים לצורה שנבחרה.']);
    await show('EXP-5', 'ניסוי חמישי', 'השוואה לערך ייחוס', [
      'משווים מדידה לערך נקוב, כמו לוחית המנוע, ולא לבסיס של ההרצה.',
      'הקבוצה מחשבת יחס או אחוז מהערך הנקוב.',
      'הבדיקה מבקשת לבחור את מקור הייחוס ולנמק למה הוא מתאים.']);
    await show('EXP-6', 'ניסוי שישי', 'השוואה בין הרצות', [
      'שתי הרצות של אותה עמדה בהגדרה שונה. אין שינוי באמצע ההרצה.',
      'השלבים: מה נשווה, הרצה א׳, תחזית לפני הרצה ב׳, הרצה ב׳ ומסקנה.',
      'לפני הרצה ב׳ הקבוצה כותבת לכל גודל: עלייה, ירידה או בלי שינוי של ממש.']);
    await show('EXP-R02', 'תרגיל 2', 'ניסוי מהקלטה', [
      'הנתונים הם הקלטה של הרצה אמיתית. התג בראש המסך אומר "הקלטה".',
      'שלבי תקלת מדידה, על נתונים שנמדדו בעמדה אמיתית.',
      'אות שלא הוקלט נשאר ברשימה ומסומן "לא בהקלטה". מי שבוחר בו מקבל הסבר ובוחר אות אחר.']);
    await show('EXP-1', 'ניסוי ראשון', 'כשהבדיקה לא מאשרת', [
      'התערבות: משהו השתנה, והקבוצה בודקת מה גרם לשינוי בפעולה אחת שאפשר לחזור עליה.',
      'הקבוצה הזו בדקה את ההסבר הלא נכון, ונשארה בשלב האימות.',
      'הטאבלט מראה מה תאם ומה לא, ומציע בדיקה נוספת או עדכון ההשערה. מותר לטעות. חשוב לבדוק.']);
  });

  await chapter('08-reports', async () => {
    await mode('teacher');
    await card('פרק 8', 'כיתה ותלמידים לאורך זמן', 'סיכום כיתה, דוח מגמה לרכז/ת, תלמיד בודד ורשימות כיתה');
    await go('te', '/teacher/class'); await sleep(1500);
    await say('בחירת כיתה ותקופה', 'בוחרים כיתה, שנת לימודים ותקופה: שבוע, חודש, שלושה חודשים או הכול.', { ring: ['te', '.chip-btn.sel'] });
    await soft('lessons', () => say('השיעורים', 'כל שיעור של הכיתה בתקופה: תאריך, ניסוי, מספר קבוצות ורמה.', { ring: ['te', '.panel >> nth=2'] }));
    await soft('abilities', () => say('יכולות חקר', 'ממוצע לכל יכולת, לכיתה ולכל תלמיד. ציון שהמורה אישר/ה גובר על ההצעה. קבוצה שעוד עובדת לא נספרת.', { ring: ['te', 'text=יכולות חקר'] }));
    await go('te', '/teacher/students'); await sleep(1500);
    await say('רשימת כיתה', 'שמות תצוגה בלבד, בלי פרטים מזהים. מוסיפים שמות ברשימה, ותלמיד שעזב מסומן כלא פעיל.', { ring: ['te', 'button:has-text("הוספה")'] });
    await soft('student', async () => {
      await say('תלמיד בודד', 'כל תלמיד בנפרד, גם כשהקבוצות מתחלפות: יכולת אחר יכולת, הניסויים שעשה, ופתקים של המורה.', { ring: ['te', 'table'] });
    });
    await say('כמה זמן שומרים', 'רשומות של תלמידים נשמרות שנה מהפעילות האחרונה ואז נמחקות. רק המורה של התלמיד רואה אותן. כל בית ספר נפרד, גם על שרת משותף.');
  });

  await chapter('09-content', async () => {
    await mode('teacher');
    await card('פרק 9', 'תוכן, עמדות ומשתמשים', 'מחולל ניסויים, עמדות מחוברות, משתמשים ופרטיות');
    await go('te', '/teacher/content'); await sleep(1500);
    await say('מחולל ניסויי חקר', 'בוחרים סוג ניסוי, עמדה, מה ישתנה בתרחיש, ורמה. המערכת בונה תרחיש, טקסטים לתלמידים ומפתח למורה.', { ring: ['te', '.panel'] });
    await soft('gen', async () => {
      await tap('te', 'button:has-text("צרו הצעה")', 1000);
      await TE().locator('.gen2-report, .note.warn, .err').first().waitFor({ timeout: 300000 });
      if (!(await TE().locator('.gen2-report').count())) throw new Error('generator: ' + (await TE().locator('.note.warn, .err').first().innerText()));
      await say('ההצעה', 'משמאל: מה הקבוצה תראה. מימין, למורה בלבד: התרחיש והמפתח.', { ring: ['te', '.gen2-grid'] });
      await say('בדיקות ההצעה', 'ההצעה עוברת בדיקות: קבוצה מדומה פותרת אותה, בדיקה של ההסבר השגוי לא מאושרת, אין מילים שחושפות את התשובה, היא מתאימה לרמה ואינה כפולה.', { ring: ['te', '.gen2-report'] });
      await say('לספרייה', 'הצעה שעברה את כל הבדיקות נכנסת לספרייה של בית הספר כטיוטה, ומופיעה בהכנת שיעור. בתי ספר אחרים לא רואים אותה. הצעה שלא רוצים: מחיקה.', { ring: ['te', '.gen2-prop .s2-pair'] });
      await tap('te', '.gen2-prop button:has-text("מחיקה")', 800);
    });
    await go('te', '/teacher/stations'); await sleep(1200);
    await say('עמדות', 'עמדות שהבקר שלהן מחובר לשרת: ערכים חיים ומצב מעטפת הבטיחות. העמדה לקריאה בלבד: אין מכאן שליטה במכשירים.', { ring: ['te', '.panel'] });
    await go('te', '/teacher/users'); await sleep(1200);
    await say('משתמשים', 'לרכז/ת: הוספת מורים ומחליפים, ואישור ספי הבטיחות של העמדה לפני עבודה בעמדה חיה.', { ring: ['te', 'h1'] });
    await go('te', '/teacher/privacy'); await sleep(1200);
    await say('פרטיות', 'מה נשמר, מי רואה מה, מה יוצא מהמערכת, וכמה זמן שומרים.', { ring: ['te', '.privacy'] });
    await card('סוף', 'מנטור מעבדה', 'הכנה, הכנת עמדה, חקר בטאבלט, מעקב חי, כל סוגי הניסויים, ציונים וסיכום לאורך זמן');
  });
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
