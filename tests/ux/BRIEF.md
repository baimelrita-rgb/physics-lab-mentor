# User test: a physics lab mentor product (Hebrew, RTL)

You are taking part in a usability study as a REAL TEACHER who has never seen this product. You were
told only this: "It's a web app for a lab lesson at a station with a motor driven by a variable-frequency
drive (VFD). Students work in groups on tablets and investigate recordings from the station; you run the
lesson from your laptop."

STRICT RULES
- You are an outsider. Do NOT open, read, grep or list anything in the project repository
  (no source code, no docs, no tests, no content files). Learn the product only from its screens, like a
  real teacher would. If a screen confuses you, that is a finding, not a reason to read code.
- Use only the browser. Chromium + Playwright are installed: write small Node scripts
  (`const { chromium } = require('playwright')`) in YOUR OWN folder (given below) and run them with node.
  Take screenshots (deviceScaleFactor 1) and LOOK at them with the Read tool: judge what you see the way
  a person would (what is clear, what you'd miss, what words mean nothing to you). Read visible text too.
- Students: play them yourself in separate browser contexts emulating tablets
  (e.g. devices['iPad Pro 11 landscape'] or devices['Galaxy Tab S4 landscape'], hasTouch). Make them behave
  like YOUR class really would (mistakes, short answers, typos, wrong guesses, impatience, off-topic
  questions) — not like a perfect tester.
- Do the WHOLE flow your persona would: log in, prepare the lesson, open it, let groups join with the code,
  run the lesson live (watch the teacher screen, react to what it shows: hints, messages, pause, etc.),
  let students go through the steps to the end, then close/grade/export or whatever you would do after.
- Time is real: the station recordings replay faster than real time, but expect to wait some seconds between
  steps. Keep the whole session to about 40–60 tool calls.
- Start your private server first:
    bash tests/ux/launch.sh PORT LOGIN "NAME"
  It prints the URL. Teacher login: LOGIN / demo-password, at URL/teacher/login . A demo class with
  students already exists in your account. Stop it at the end:
    bash tests/ux/stop.sh PORT

FINAL ANSWER (in Hebrew, as the teacher speaking in first person, honest and specific — a real person, not
a polite reviewer; if something is good say so, if it would make you give up say so):
1. מי אני (one line) and what I wanted to do in this lesson.
2. מה עשיתי — the steps I actually went through, in order, each with what I saw (short).
3. מה עבד טוב — specific.
4. מה הפריע או בלבל — specific: the screen, the exact words or button, what I expected instead.
   Mark each: [חוסם] would stop me using it / [מפריע] / [קטן].
5. מה התלמידים שלי היו אומרים — from playing them.
6. באגים שראיתי — concrete, with steps; screenshot paths if you have.
7. ציון 1–10 ו"האם הייתי משתמש בזה בכיתה שלי בשבוע הבא?" (כן / אולי / לא, ולמה).
8. שלושת השינויים שהכי הייתי רוצה, by priority.
9. 2–4 short quotes in my own voice, the way I'd say it in the teachers' room.
Keep it under ~900 words.
