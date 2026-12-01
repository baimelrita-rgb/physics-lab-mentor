import { TeacherHeader } from "./Teacher";

/** Privacy page for teachers and the school (improvement plan A7, U11). What the system keeps, who sees it,
 *  and a proposed retention policy that the school has to approve: it is not yet a decision. */
export function Privacy() {
  return (
    <div className="t-page">
      <TeacherHeader tab="live" />
      <div className="t-wrap privacy">
        <h1>פרטיות ושמירת מידע</h1>
        <section className="panel t-section">
          <h2>מה נשמר</h2>
          <ul>
            <li><b>שם תצוגה בלבד לכל תלמיד</b> (מומלץ שם פרטי ואות). בלי מספר זהות, בלי כתובת ובלי פרטי קשר.</li>
            <li>מה שהקבוצה עשתה בתרגיל: תחזית, השערות, קריאות, נימוקים, שאלות למנטור ותשובת היציאה.</li>
            <li>ציון מוצע, ציון שאושר בידי המורה, והערת המורה.</li>
          </ul>
        </section>
        <section className="panel t-section">
          <h2>מי רואה</h2>
          <ul>
            <li><b>מורה:</b> את השיעורים והכיתות שלה בלבד. מורה בבית ספר אחר לא רואה אותם.</li>
            <li><b>רכז/ת:</b> דוח מגמה של הכיתות בבית הספר, בלי שמות של תלמידים או של קבוצות, ואישור תוכן.</li>
            <li><b>מחליף/ה:</b> מפעיל/ה שיעור שהוכן, ולא רואה רשימות כיתה, דוחות או עריכת תוכן.</li>
            <li><b>תלמידים:</b> רואים רק את העבודה של הקבוצה שלהם, ובמסך ההצטרפות את שמות הכיתה לסימון. כדאי לסגור שיעור בסופו.</li>
          </ul>
        </section>
        <section className="panel t-section">
          <h2>מה יוצא מהמערכת</h2>
          <ul>
            <li>כשמחוברים ל־Claude, נשלח לו רק הטקסט שהקבוצה כתבה והניסוח המאושר שהוא מנסח מחדש. <b>לא נשלחים שמות</b> של תלמידים או של קבוצות, ולא מפתח התשובות.</li>
            <li>גיבויים מוצפנים. בלי מפתח ההצפנה אי אפשר לקרוא אותם.</li>
            <li>שגיאות שרת נרשמות בלי טקסט של תלמידים.</li>
          </ul>
        </section>
        <section className="panel t-section">
          <h2>כמה זמן שומרים <span className="chip draft">הצעה, לאישור הנהלת בית הספר</span></h2>
          <ul>
            <li>עבודת קבוצות ושיעורים: עד סוף שנת הלימודים הבאה.</li>
            <li>תלמיד שעזב: מסומן כלא פעיל, וההיסטוריה שלו נמחקת בתום אותה תקופה.</li>
            <li>בקשת הורה למחיקה: מוחקים את שם התלמיד מהרשימה, והעבודה נשארת בלי שם.</li>
          </ul>
          <p className="muted sm">הנוסח הזה עוד לא החלטה. נדרש אישור של הנהלת בית הספר ושל היועצת לפני שימוש עם תלמידים אמיתיים.</p>
        </section>
      </div>
    </div>
  );
}
