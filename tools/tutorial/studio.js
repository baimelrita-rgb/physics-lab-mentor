// Tutorial video on the real system: the student tablet and the teacher's screen side by side, large Hebrew
// captions, a visible mouse with click marks, and an inquiry experiment from preparation to reports.
// One video per chapter; make_video.sh adds the (optional) voice and joins the chapters.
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
async function saveWindow() {
  await pick(await now()); await sleep(200);
  await tap('st', ST().getByRole('button', { name: /שמרו מדידה/ }).first(), 700);
}

/* ================================================================ chapters */
(async () => {
  fs.mkdirSync(path.join(OUT, 'voice'), { recursive: true });

  await chapter('01-intro', async () => {
    await mode('teacher');
    await card('פרק 1', 'היכרות עם המערכת', 'מה המערכת עושה, ואיך נכנסים');
    await go('te', '/');
    await say('מה זה מנטור מעבדה', 'מנטור מעבדה מלווה קבוצות תלמידים בניסוי חקר בעמדה של מעבדת הפיזיקה: בוחרים מה למדוד, מודדים, מציעים הסברים, בודקים אותם ומסיקים.');
    await say('בלי תשובות מוכנות', 'המנטור שואל שאלות ונותן רמזים, אבל לא מגלה את התשובה. ההתקדמות היא לפי ראיות מהמדידות, לא לפי כפתור.');
    await go('te', '/teacher/login');
    await say('כניסת מורים', 'כל מורה נכנסת עם שם משתמש וסיסמה. תלמידים לא צריכים סיסמה: הם מצטרפים עם קוד של שיעור.', { ring: ['te', '.join-box'] });
    await type('te', '#u', 'rita', 90);
    await type('te', '#p', 'demo-password', 35);
    await tap('te', 'button[type=submit]', 1500);
    await say('מסך הבית', 'השיעור החי, השיעור הבא וכל השיעורים. למעלה הלשוניות: היום, הכנת שיעור, כיתות, עמדות ותוכן.', { ring: ['te', '.t-tabs'] });
  });

  await chapter('02-prep', async () => {
    await mode('teacher');
    await card('פרק 2', 'הכנת שיעור', 'כיתה, ניסוי, תצוגה מקדימה, הגדרה, מה פעיל בשיעור, ועזרה וציון');
    await go('te', '/teacher/prep');
    await say('כיתה ועמדות', 'בוחרים כיתה, מועד ומספר קבוצות. למטה רואים אילו עמדות זמינות.', { ring: ['te', '.prep-row'] });
    await tap('te', `.prep-row .chip-btn:has-text("${CLASS}")`, 500);
    await tap('te', '.prep-nav .primary', 900);
    await say('הניסוי', 'בוחרים ניסוי חקר. ליד כל ניסוי כתוב סוג הניסוי, מקור הנתונים (סימולציה, הקלטה או עמדה חיה), ואם התוכן מאושר.', { ring: ['te', '.picker-list'] });
    await tap('te', 'button.picker-item:has-text("ניסוי ראשון")', 500);
    await tap('te', '.prep-nav .primary', 1000);
    await say('תצוגה מקדימה', 'השלבים שהקבוצות יעברו, מבחירת אותות ועד מסקנה. המסקנה המצופה מוצגת למורה בלבד.', { ring: ['te', '.pv-inq'] });
    await tap('te', '.prep-nav .primary', 1000);
    await say('הגדרות הניסוי', 'מהירות ההרצה, ועזרים לתלמידים שמסומנים לפי רמת הכיתה. אפשר לשנות לכל הכיתה, ובזמן השיעור לכל קבוצה.', { ring: ['te', '.panel.t-section'] });
    await tap('te', 'label.prep-check:has-text("עברתי על ההגדרה")', 500);
    await tap('te', '.prep-nav .primary', 1000);
    await say('מה פעיל בשיעור', 'כל עזר אפשר להפעיל או לכבות לשיעור הזה: רמזים, שאלה פתוחה למנטור, תפקידים בזוג ועוד.', { ring: ['te', '.prep-mods'] });
    await tap('te', 'label.prep-mod:has-text("תדריך בטיחות")', 700);
    await say('תדריך בטיחות', 'בעמדה חיה התדריך פועל מעצמו. כאן הפעלנו אותו גם בסימולציה: כל קבוצה תאשר אותו בטאבלט לפני שמתחילים.', { ring: ['te', 'label.prep-mod:has-text("תדריך בטיחות")'] });
    await tap('te', '.prep-nav .primary', 1000);
    await tap('te', 'text=פתיחת השיעור עכשיו', 1800);
    shared.code = (await TE().textContent('.t-code-n')).trim();
    shared.lesson = new URL(TE().url()).pathname;
    await say('השיעור פתוח', 'המערכת יצרה קוד בן שש ספרות. הקבוצות מקלידות אותו בטאבלט כדי להצטרף.', { ring: ['te', '.t-code-n'] });
  });

  await chapter('03-start', async () => {
    await mode('split');
    await card('פרק 3', 'קבוצה מתחילה', 'הצטרפות, תדריך בטיחות, בחירת אותות ומדידת בסיס. משמאל: מה המורה רואה באותו זמן');
    await go('te', shared.lesson);
    await go('st', `/join?code=${shared.code}`);
    await say('הצטרפות', 'מקלידים את שם הקבוצה, וכל תלמיד מסמן את השם שלו מרשימת הכיתה.', { ring: ['st', '.join-box'] });
    await type('st', '#label', 'קבוצה א');
    for (const n of ['נועה כ.', 'עומר ל.']) await tap('st', `.join-members button:has-text("${n}")`, 300);
    await tap('st', 'button:has-text("הצטרפו")', 1800);
    shared.station = new URL(ST().url()).pathname;
    await say('תדריך בטיחות', 'לפני שמתחילים: כללי הבטיחות של העמדה, וליד כל כלל למה הוא חשוב. העבודה מתחילה רק אחרי אישור.', { ring: ['st', '.wb-brief'] });
    await tap('st', 'button:has-text("קראנו והבנו")', 1200);
    await say('המשימה', 'למעלה השלבים של הניסוי. השלב הראשון: לבחור אילו אותות למדוד, ולכתוב למה.', { ring: ['st', '.wb-steps'] });
    for (const n of ['תדר בפועל', 'זרם מנוע', 'דרגת עומס', 'מהירות ציר']) await tap('st', ST().getByRole('button', { name: n, exact: true }), 250);
    await type('st', '.wb-field textarea', 'נשווה את התדר ואת דרגת העומס כדי לדעת מה גרם לשינוי בזרם', 25);
    await tap('st', ST().getByRole('button', { name: 'התחילו את הניסוי' }), 1200);
    await say('המורה רואה', 'בכרטיס הקבוצה: השלב, כמה זמן היא בו, ההסבר המוביל וכמה רמזים קיבלה.', { ring: ['te', '.t-card'] });
    await untilSecond(14);
    await say('גרפים חיים', 'הגרפים מתעדכנים בזמן ההרצה. כדי למדוד, בוחרים חלון יציב בגרף ושומרים אותו כבסיס.', { ring: ['st', '.wb-graph-stack'] });
    await tap('st', ST().getByRole('button', { name: /^רמז · נשארו/ }), 900);
    await say('רמז', 'רמז הוא שאלה שמכוונת, לא תשובה. אחרי רמז יש השהיה קצרה, כדי שהקבוצה תנסה קודם בעצמה.', { ring: ['st', '.wb-mentor'] });
    await type('st', '.wb-ask-in', 'מה זה חלון יציב?', 50);
    await tap('st', ST().getByRole('button', { name: 'שאלו', exact: true }), 1200);
    await say('שאלה למנטור', 'שאלה על מושג נענית מהמילון של הכיתה, ברמה שלה.', { ring: ['st', '.wb-chat'] });
    await pick(13); await sleep(300);
    await tap('st', ST().getByRole('button', { name: /שמרו מדידה/ }).first(), 900);
    await say('מדידת בסיס', 'החלון נשמר בטבלה עם ממוצע, פיזור ויחידות. רק חלון יציב מתקבל.', { ring: ['st', '.wb-table'] });
  });

  await chapter('04-inquiry', async () => {
    await mode('split');
    await card('פרק 4', 'חקר עד מסקנה', 'תחזית, שינוי, הסברים, תכנון בדיקה, אימות, מסקנה ושאלת העברה');
    await go('te', shared.lesson); await go('st', shared.station); await sleep(1200);
    await type('st', '.wb-step-panel textarea', 'אם דרגת העומס תעלה, אנחנו מצפים שהזרם יעלה והתדר יישאר', 25);
    await tap('st', ST().getByRole('button', { name: 'שמרו תחזית' }), 900);
    const t0 = await now(); await untilSecond(t0 + 5);
    await saveWindow();
    await say('חלון לא יציב', 'אם הערכים עוד זזים, המדידה נדחית, והמסך כותב למה. הקבוצה מחכה ומנסה שוב.', { ring: ['st', '.wb-main'] });
    for (let k = 0; k < 15 && !(await ST().locator('.wb-hyp').count()); k++) { await sleep(1000); await saveWindow(); }
    await say('הסברים', 'לפחות שני הסברים, ולכל אחד: מה נצפה למצוא אם הוא נכון. בוחרים הסבר מוביל.', { ring: ['st', '.wb-hyp'] });
    const tas = ST().locator('.wb-hyp textarea');
    await type('st', tas.nth(0), 'דרגת העומס עלתה', 30); await type('st', tas.nth(1), 'ביומן נראה שינוי של דרגת העומס, והתדר בפועל יישאר', 20);
    await type('st', tas.nth(2), 'התדר ירד', 30); await type('st', tas.nth(3), 'בגרף התדר בפועל נראה ירידה', 20);
    await ST().locator('.wb-radio input').first().check();
    await tap('st', ST().getByRole('button', { name: 'שמרו את ההסברים' }), 1000);
    await say('תכנון בדיקה', 'מה משנים, מה נשאר קבוע, ומה יקבע שההסבר נכון. הבדיקה רצה רק אחרי כרטיס קבלה.', { ring: ['st', '.wb-fs'] });
    await tap('st', ST().getByRole('button', { name: 'L1', exact: true }), 300);
    await tap('st', ST().getByRole('button', { name: 'תדר בפועל', exact: true }), 300);
    await ST().locator('.wb-fs select').selectOption({ label: 'זרם מנוע' });
    await ST().locator('.wb-fs input[type=number]').last().fill('0.05');
    await type('st', '.wb-fs textarea', 'אם הזרם יישאר גבוה גם אחרי החזרת העומס', 25);
    await tap('st', ST().getByRole('button', { name: 'הציגו כרטיס קבלה' }), 1000);
    await tap('st', ST().getByRole('button', { name: 'אשרו בדיקה' }), 800);
    await ST().locator('.wb-swap').waitFor({ timeout: 10000 });
    await say('מחליפים תפקידים', 'בזוג, אחד מפעיל את המסך והשני מתעד. לפני מדידת האימות הם מתחלפים, כדי ששניהם יעבדו עם הנתונים.', { ring: ['st', '.wb-swap'] });
    await tap('st', ST().getByRole('button', { name: 'החלפנו תפקידים' }), 900);
    const t1 = await now(); await untilSecond(t1 + 10);
    for (let k = 0; k < 30 && !(await ST().getByRole('button', { name: 'שמרו מסקנה' }).count()); k++) { await saveWindow(); await sleep(1800); }
    await say('אימות', 'המדידה אחרי הבדיקה נשווית לתחזית. התוצאה כתובה במילים, עם המספרים מהטבלה.', { ring: ['st', '.wb-step-panel'] });
    await type('st', '.wb-step-panel textarea', 'בתדר 35 הרץ הזרם עלה מ־0.73 אמפר ל־0.94 אמפר כשדרגת העומס עלתה, וכשהחזרנו את העומס הוא חזר ל־0.73 אמפר', 12);
    for (const n of ['בסיס', 'אחרי השינוי', 'אימות']) await tap('st', ST().locator('.wb-step-panel .s2-cite', { hasText: n }), 200);
    await tap('st', ST().getByRole('button', { name: 'שמרו מסקנה' }), 900);
    await say('שאלת העברה', 'שאלה אחת על ניסוי אחר. תשובה בלי נימוק לא מתקבלת.', { ring: ['st', '.wb-step-panel'] });
    await type('st', '.wb-step-panel textarea', 'נשנה רק דבר אחד בכל פעם ונשאיר את השני קבוע, ונשווה חלונות יציבים לבסיס', 15);
    await tap('st', ST().getByRole('button', { name: 'שלחו תשובה' }), 1400);
    await say('סיכום אישי', 'בסוף הקבוצה מקבלת סיכום: מה עשתה טוב, מה לשפר, ושאלה למחשבה.', { ring: ['st', '.wb-ended'] });
  });

  await chapter('05-teacher', async () => {
    await mode('teacher');
    await card('פרק 5', 'המורה בזמן השיעור', 'התראות, יומן הקבוצה, ניהול קבוצות, פתק ואישור ציון');
    // A second group joins, and then continues on another tablet.
    const roster = (await api('GET', `/join/${shared.code}`)).roster;
    await api('POST', '/join', { code: shared.code, label: 'קבוצה ב', members: roster.filter((r) => r.name === 'דנה ש.').map((r) => r.id) }, 'b1');
    await api('POST', '/join', { code: shared.code, label: 'קבוצה ב', members: [], resume: true }, 'b2');
    await go('te', shared.lesson); await sleep(1500);
    await say('עברו לטאבלט אחר', 'קבוצה ב המשיכה בטאבלט אחר, והטאבלט הקודם נותק. המורה בודקת שזו אותה קבוצה ומסמנת בדקתי.', { ring: ['te', '.t-alert'] });
    await tap('te', '.t-alert button:has-text("בדקתי")', 1000);
    await tap('te', TE().locator('.t-card', { hasText: 'קבוצה א' }).locator('text=פתח יומן'), 1400);
    await say('יומן הקבוצה', 'כל מה שהקבוצה עשתה על ציר זמן: התלמידים, המנטור, המורה והעמדה. ניסיונות מוקדמים ותיקונים מסומנים.', { ring: ['te', '.t-tl'] });
    await tap('te', 'summary:has-text("הקבוצה:")', 800);
    await say('ניהול הקבוצה', 'כאן מתקנים שם, מעדכנים מי בקבוצה, מאחדים שני כרטיסים של אותה קבוצה, ומפעילים תצוגה פשוטה בטאבלט.', { ring: ['te', '.t-group'] });
    await type('te', '.t-group textarea', 'עבדו מסודר. לחזור איתם על יחידות של זרם', 25);
    await tap('te', '.t-group button:has-text("שמירת הפתק")', 900);
    await say('פתק בלי ציון', 'פתק על הקבוצה נשמר בלי לגעת בציון, ומופיע בדוח של כל תלמיד בקבוצה.', { ring: ['te', '.t-group'] });
    await say('יכולות', 'ארבע יכולות חקר, 0 עד 2 בכל אחת, עם הצעה והסבר. ציון ששונה מההצעה צריך הערה קצרה.', { ring: ['te', '.t-abil'] });
    await tap('te', '.t-drawer button:has-text("אישור הציון")', 1200);
    await tap('te', '.t-drawer .x.big', 800);
    await say('ייצוא', 'ייצוא ציונים לפי תלמיד, מוכן ליומן הציונים, או לפי קבוצה.', { ring: ['te', 'summary:has-text("ייצוא ציונים")'] });
  });

  await chapter('06-reports', async () => {
    await mode('teacher');
    await card('פרק 6', 'כיתה, תלמידים ותוכן', 'יכולות לאורך זמן, תלמיד בודד, ומחולל ניסויי חקר');
    await go('te', '/teacher/class'); await sleep(1200);
    await say('כיתה לאורך זמן', 'כל השיעורים של הכיתה, והיכולות של כל תלמיד בממוצע. דוח הרכז מציג את אותו דבר בלי שמות.', { ring: ['te', '.panel >> nth=2'] });
    await go('te', '/teacher/students'); await sleep(1200);
    await say('תלמידים', 'כל תלמיד בנפרד, גם כשהקבוצות מתחלפות: יכולת אחר יכולת, ניסויים, ופתקים של המורה.', { ring: ['te', 'table'] });
    await go('te', '/teacher/content'); await sleep(1200);
    await say('מחולל ניסויים', 'בוחרים סוג ניסוי, עמדה ומה משתנה. המערכת בונה הצעה, ובודקת שקבוצה מדומה מצליחה לפתור אותה ושאין בה מילים שחושפות תשובה.', { ring: ['te', '.panel'] });
    await card('סוף', 'מנטור מעבדה', 'הכנה, ניסוי חקר בטאבלט, מעקב חי, ציונים וסיכום לאורך זמן');
  });
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
