/** Words the screens show instead of internal codes (improvement plan A6, U10): one place. */

/** "EX-01" -> "תרגיל 1". */
export const exerciseName = (id: string) => `תרגיל ${Number(id.split("-").pop())}`;

/** The mentor's source, for teachers: no talk of "simulated" or "keys" outside the settings. */
export function mentorLabel(provider: string | undefined | null, live: boolean | null): string {
  if (provider === "claude") return `מנטור: Claude ${live ? "(פעיל)" : "(לא זמין)"}`;
  return "מנטור: תשובות מאושרות";
}
export const mentorHelp = (provider: string | undefined | null) =>
  provider === "claude" ? "המנטור והמחולל עובדים עם Claude. כל ניסוח נבדק לפני שהוא מגיע לתלמידים."
  : "המנטור עונה בטקסטים שאושרו מראש. כדי שינסח לפי מה שהקבוצה כתבה, מגדירים חיבור ל־Claude (למנהל המערכת).";


/** Round 2, 5.6: "רמז אחד", "שני רמזים", "3 רמזים" (masculine) and "קבוצה אחת", "שתי קבוצות" (feminine). */
export const countM = (n: number, one: string, many: string) => n === 1 ? `${one} אחד` : n === 2 ? `שני ${many}` : `${n} ${many}`;
export const countF = (n: number, one: string, many: string) => n === 1 ? `${one} אחת` : n === 2 ? `שתי ${many}` : `${n} ${many}`;
