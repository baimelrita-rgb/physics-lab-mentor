# דוח פערים · גרסה 2 מול טבלת הדרישות

נכון ל־8 בדצמבר 2026, אחרי שלבים 1–10 של [תוכנית השינוי](23-change-plan-v2.md). הדוח עובר על כל שורה בטבלת הדרישות (REQ) של [docs/21](21-architecture-v2.md), סעיף 1.2, ובודק אם שלד ניסויי החקר מממש אותה. רק הקוד החדש נספר כראיה: `lab/flow/`, `measure.py`, `tests_plan.py`, `abilities.py`, שולחן העבודה ב־`apps/web/src/workbench/` ו־`FlowTeacher.tsx`. הקוד הישן (`lab/session.py`, `Station.tsx`) הוסר ב־8 בדצמבר 2026. בטבלה, `session.py` הוא `lab/flow/session.py`; מספרי השורות הם מזמן כתיבת הדוח.

לכל שורה יש ראיה: מקום בקוד ומבחן (`apps/api/tests/`) או הליכה בדפדפן (`tests/e2e/`). מקרא: ✓ ממומש ונבדק · ◐ חלקי · ✗ לא ממומש · — מחוץ להיקף (עמדה חיה).

## סיכום

| מצב | מספר דרישות |
|---|---|
| ✓ ממומש ונבדק | 49 |
| ◐ חלקי | 3 |
| ✗ לא ממומש | 1 |
| — מחוץ להיקף | 1 |
| **סה״כ** | **54** |

בנוסף, `tests/qa/flow_qa.py` מריץ על כל 13 ניסויי החקר את אותן בדיקות קבלה: פתירות, אין מילת תשובה במסכי הקבוצה, מסכי המורה, הדוחות ודף ההכנה. כל 66 הבדיקות עוברות.

## מה כדאי לסגור קודם

הסדר לפי מה שמורה תרגיש בשיעור אמיתי:

1. ~~**מראה של מסך התלמיד למורה (REQ-R-02)**~~ נסגר (9 בדצמבר 2026): ביומן הקבוצה יש ״👁 מה הקבוצה רואה עכשיו״, שפותח את מסך הקבוצה לצפייה בלבד.
2. ~~**תפקידים בזוג (REQ-W-01)**~~ נסגר (9 בדצמבר 2026): מפעיל/ה ומתעד/ת בכותרת הטאבלט, ומדידת האימות נפתחת רק אחרי החלפה.
3. ~~**שאלת ההעברה (REQ-C-02)**~~ נסגר: לפי החלטת בעלת המוצר (8 בדצמבר 2026), מתקבלת רק תשובה מנומקת. מהניסיון השני הקבוצה מקבלת הצעה לבקש את המורה, ובכרטיס של המורה מופיעה התראה.
4. ~~**ערוץ שלא הוקלט (REQ-S-04)**~~ נסגר (9 בדצמבר 2026): הערוץ מופיע ברשימה עם ״לא בהקלטה״, ובחירה בו מסבירה ומחזירה את הבחירה.
5. **דחיית הצעה של המנטור (REQ-T-06, ✗): הוחלט להשאיר (9 בדצמבר 2026).** המנטור שואל ולא מציע בדיקות, ולכן אין הצעה לדחות. זו החלטה של בעלת המוצר, לא פער פתוח.
6. ~~**"לא נרשמה הוראה" (REQ-E-02) וערוץ חיוני שחסר (REQ-M-08)**~~ נסגרו (9 בדצמבר 2026): תג ״הוראה״ בכרטיס, ״לא נרשמה הוראה״ שונה מ״לא השתנה״, ו״חסר {שם}״ בכרטיס.
7. ~~**הקפאה וחזרה לרגע שמור (REQ-M-05), מסך הסיום (REQ-C-04) ובדיקת מוכנות (REQ-R-07)**~~ נסגרו (9 בדצמבר 2026).

המבחנים שחסרו (REQ-H-03, V-02, G-02, G-05, M-07) נוספו ב־`test_requirement_gaps.py`. המבחן של H-03 מצא באג: אחרי ״חזרה להשערה״ הקבוצה דולגה מיד בחזרה לבדיקה, כי ההשערות הקודמות כבר עמדו בכלל השלב. תוקן (`revising`). נשארו חלקיים: REQ-T-05, REQ-T-07 ו־REQ-D-01; ולא ממומש בכוונה: REQ-T-06 (המנטור לא מציע בדיקות; החלטת בעלת המוצר). בנוסף, בקובץ ההקלטה אין מכשיר ייחוס ואין יומן אירועים נפרד (REQ-D-01). זה תלוי בנתונים מתלם.

## הטבלה המלאה

| REQ | הדרישה | מצב | ראיה | מה חסר |
|---|---|---|---|---|
| REQ-M-01 | בחירת אותות להשוואה לפני המדידה, ושמירתה | ✓ | `flow/session.py:246` (`do_task`, יומן `task.signals`) · `test_flow.py::test_lesson_join_and_actions_through_the_api` (בודק `task.signals` ביומן המורה) | |
| REQ-M-02 | מדידת בסיס כחלון עם ערכים ויחידות, רק כשהחלון יציב | ✓ | `session.py:312-348`, `measure.py:114` · `test_measure.py::test_a_stable_baseline_window_with_mean_and_spread`, `test_flow.py::test_lesson_join_and_actions_through_the_api` (חלון לא תקין מחזיר 409) | |
| REQ-M-03 | חיווי "ממתין להתייצבות" / "חלון יציב", ודחיית נקודה במעבר עם הסבר | ✓ | `measure.py:182` (`stable_now`), `Workbench.tsx:142` · `test_measure.py::test_the_live_indicator`, `test_flow.py::test_a_window_during_the_change_is_refused_and_kept_for_the_teacher` | |
| REQ-M-04 | שורת מדידה: כל הערוצים מאותה דגימה | ✓ | `measure.py:205` (`snapshot`), `session.py:358-379` · `test_measure.py::test_a_snapshot_takes_every_channel_from_one_sample`, `test_flow_faults.py::test_exp3_a_row_after_the_stop_is_questioned_and_the_moment_before_is_saved` | |
| REQ-M-05 | הקפאה, סמן אחורה, חזרה לרגע שמור ושחרור | ✓ | `Workbench.tsx` (הקפאה ושחרור, `Table`: ״↩״ בכל שורה מקפיא את הגרף והכרטיסים בסוף החלון שלה), חצי הזמן בשורת מדידה · `tests/e2e/workbench.cjs` (חזרה לרגע מהטבלה ושחרור), `tests/e2e/faults.cjs:53-61` | חצי הזמן מופיעים רק בשורת מדידה (snapshot), לא בתרגילי חלון |
| REQ-M-06 | רזולוציית זמן של 0.1 ש׳ בניסויי תקלה | ✓ | `session.py:1050` (`dt` בתצוגה), `Workbench.tsx:85-87` · `test_flow_faults.py::test_through_the_api_and_after_a_restart` (`dt == 0.1`), `test_exp3_..._moment_before_is_saved` (שורה ב־tf+0.2) | |
| REQ-M-07 | כל קריאה נושאת מקור, ערוץ/מוליך, זמן, ערך ויחידה, וסוג ערך | ✓ | `measure.py` (`snapshot`: ערך, יחידה, איכות, גיל, מקור וסוג ערך; `channel_meta`) · `test_requirement_gaps.py::test_m07_a_saved_row_keeps_source_and_value_kind`, `test_measure.py::test_two_readings_must_match_to_be_compared` | סוג הערך לא מוצג לתלמיד |
| REQ-M-08 | חיווי רעננות ותקפות לכל כרטיס; "חסר תדר בפועל" כשערוץ חיוני חסר | ✓ | `Workbench.tsx` (טרי / ישן / ״חסר {שם}״), `TaskPanel` (התראה כשאות חובה לא הוקלט), `measure.py:127-132` · `test_measure.py::test_too_short_missing_and_stale_windows`, `test_unrecorded.py` | תצוגת הרעננות בכרטיס לא נבדקת ב־e2e |
| REQ-M-09 | טבלת השוואה של שלוש נקודות עם הפרשים ויחידות | ✓ | `measure.py:218` (`table`), `session.py:1029-1043`, `Workbench.tsx:266` · `test_measure.py::test_the_comparison_table_has_differences_with_units` | |
| REQ-M-10 | גרפים על ציר זמן משותף, עם סמן אחד שקורא את כל הערוצים | ✓ | `SyncGraphs.tsx:31-62` (ציר אחד, בחירה אחת לכל הגרפים), `Workbench.tsx:115` (הכרטיסים קוראים את רגע הסמן) · `tests/e2e/faults.cjs:52-61`, `tests/e2e/workbench.cjs` | |
| REQ-E-01 | יומן אירועים נגיש לתלמיד עם חותמות זמן על אותו ציר | ✓ | `session.py:1073` (`engine.events("student")`), `Workbench.tsx:185-188` · `test_flow.py::test_the_whole_loop_of_exercise_1` ("בקשת התלמידים אושרה" ביומן), `test_run_engine.py::test_phase_loss_and_trip_as_generic_transforms` ("היציאה נחסמה") | |
| REQ-E-02 | הבחנה בין פקודה למדידה; "לא נרשמה הוראה" שונה מ"לא השתנה" | ✓ | `ST-MOT-VFD.yaml` (`f_set_hz`, `load_cmd`: `source: command`), `flow/session.py` (`unrecorded_text`: ״לא נרשמה הוראה… זה לא אומר שהערך לא השתנה״), `Workbench.tsx` (תג ״הוראה״ בכרטיס, ״לא נרשמה הוראה״ כשהערך חסר) · `test_unrecorded.py::test_a_command_channel_is_marked_as_an_instruction` | |
| REQ-E-03 | מצב הווסת כערוץ: פועל או יציאה חסומה | ✓ | `session.py:406-425` (`state_channels`, `off_states`), `ST-MOT-VFD.yaml:129` · `test_flow_faults.py::test_exp3_a_row_after_the_stop_is_questioned_and_the_moment_before_is_saved` | |
| REQ-E-04 | אירוע מתוסרט לפי תנאי: אחרי בסיס, בזמן, או בהפעלת המורה | ✓ | `session.py:351` (`engine.mark("baseline_saved")`), `app.py:1909` · `test_run_engine.py::test_the_time_gate`, `test_run_engine.py::test_the_teacher_starts_a_scripted_event`, `test_flow_faults.py::test_exp3_the_teacher_card_waits_for_the_event` | |
| REQ-E-05 | המורה רואה כרטיס אירוע ומפתח; התלמיד רק מדידות ויומן | ✓ | `flow/teacher.py:315-324` (`detail`: key, teacher_events) · `test_flow.py::test_the_information_wall_of_the_student_view`, `test_flow.py::test_lesson_join_and_actions_through_the_api` | |
| REQ-S-01 | מקור מדידה עצמאי לאותו מוליך, לפי מוליך ושנייה | ✓ | `tests_plan.py:99` (`reveal_target`), `session.py:450` · `test_flow_faults.py::test_exp3_the_independent_source_needs_the_same_conductor_and_moment_and_a_prediction` | |
| REQ-S-02 | ייחוס נחשף רק אחרי בחירת מוליך וזמן ותחזית | ✓ | `tests_plan.py:145-153`, `session.py:550-557` · `test_flow_faults.py::test_exp3_the_independent_source_...` (תכניות שנדחו לא חושפות; אין קריאה בתצוגה לפני האישור) | |
| REQ-S-03 | התאמת השוואה: אותו מוליך, רגע, גודל ויחידה; אי־התאמה מוצגת וניתנת לתיקון | ✓ | `tests_plan.py:110-131` (`mismatch_pair`), `tests_plan.py:451-454` (`wrong_reference`) · `test_flow_faults.py::test_exp3_the_independent_source_...`, `test_flow_compare.py::test_a_reference_must_describe_the_same_quantity_in_the_same_unit` | |
| REQ-S-04 | ערוץ שלא הוקלט: "הערוץ לא הוקלט", והבחירה חוזרת לתלמיד | ✓ | `flow/session.py` (`unrecorded_roles`, `unrecorded_text`, `do_task`), `Workbench.tsx` (`TaskPanel`: ״· לא בהקלטה״) · `test_unrecorded.py::test_an_unrecorded_signal_is_listed_and_marked`, `test_choosing_it_explains_and_gives_the_choice_back` | בהצעת בדיקה, פריט ״מה קבוע״ על ערוץ שלא הוקלט עדיין נשמט (`tests_plan.py`, `_hold_items`) |
| REQ-H-01 | לפחות שני הסברים חופשיים, ובחירת הסבר מוביל | ✓ | `session.py:508-520`, `A-INTERVENE.yaml` (`count: hypotheses, gte: 2`, `has: leading`) · `test_flow.py::test_the_whole_loop_of_exercise_1` | |
| REQ-H-02 | לכל הסבר: מה מצפים למצוא אם הוא נכון | ✓ | `session.py:521-522` (`guess_without_evidence`), `A-INTERVENE.yaml` (`has: expectation, for: each_hypothesis`) · `test_flow.py::test_the_whole_loop_of_exercise_1`, `test_flow_faults.py::test_exp4_naming_a_sensor_fault_...` | |
| REQ-H-03 | שמירת הניסיון הראשון וכל תיקון ("השערה נשמרה · דרוש אימות") | ✓ | `session.py` (כל שמירה נוספת לרשימה; `revising`: חזרה להשערה נשארת בשלב עד שהקבוצה שומרת), `flow/teacher.py` (סימון "תיקון"), `Workbench.tsx` (״השערה נשמרה · דרוש אימות״) · `test_requirement_gaps.py::test_h03_the_first_hypotheses_and_every_correction_are_kept` | |
| REQ-T-01 | הצעת בדיקה: פעולה אחת מהמותרות, מה קבוע, תחזית ומה ישנה את הדעה | ✓ | `tests_plan.py:562-633` (`build`) · `test_flow.py::test_the_whole_loop_of_exercise_1`, `test_flow.py::test_plans_that_cannot_run` | |
| REQ-T-02 | בדיקה שמשנה יותר ממשתנה אחד נדחית, וחוזרים לעריכה | ✓ | `tests_plan.py:573-574`, `tests_plan.py:599-600` · `test_flow.py::test_plans_that_cannot_run` (`two_variables`, השלב נשאר `test`) | |
| REQ-T-03 | כרטיס קבלה עם תנאים מספריים לפני האישור | ✓ | `tests_plan.py:275-292,620-631`, `Workbench.tsx:495-507` · `test_flow.py::test_the_whole_loop_of_exercise_1` (ארבעה פריטים בכרטיס, עם טווח) | |
| REQ-T-04 | "אשר בדיקה" ו"ערוך הצעה"; ביצוע ורישום "בקשת תלמיד אושרה" | ✓ | `session.py:573-581`, `Workbench.tsx:504-505` · `test_flow.py::test_the_whole_loop_of_exercise_1` (שורה 68), `tests/e2e/workbench.cjs` (צילום 6-card) | |
| REQ-T-05 | תחזית כפולה לבדיקת מקור: אם השינוי אמיתי, ואם רק הדיווח השתנה | ◐ | `tests_plan.py:135-153` (`expect`: change או baseline) · `test_flow_faults.py::test_exp4_two_paths_on_the_same_record_get_different_feedback` | ההצעה שומרת תחזית אחת (בוחרים בין שתי האפשרויות); שתי התחזיות נכתבות רק כציפיות של ההסברים, לא בהצעת הבדיקה |
| REQ-T-06 | דחיית הצעה של המנטור עם נימוק, ושמירת בדיקה חלופית | ✗ | אין קוד מתאים ב־`flow/` או ב־`workbench/` | המנטור לא מציע בדיקה, ואין מסך לדחיית הצעה עם נימוק |
| REQ-T-07 | בקשה להפעיל מחדש מופנית להקלטה; התערבות בציוד נמסרת למורה | ◐ | `session.py:787-794` (`do_problem`: "בעיה בעמדה" למורה) · `test_flow.py::test_help_in_every_phase` | אין טיפול בבקשה להפעלה מחדש ואין הפניה להקלטה הקיימת; יש רק כפתור כללי של בעיה בעמדה |
| REQ-V-01 | מדידת אימות כחלון יציב אחרי הפעולה | ✓ | `session.py:321-323` · `test_flow.py::test_a_verify_window_must_follow_the_test` | |
| REQ-V-02 | הכרעה דטרמיניסטית: תואם / טרם אומת / לא תקף, בבדיקה מסודרת | ✓ | `tests_plan.py` (`verdict`: תנאים, תוקף החלון, ואז הערך) · `test_flow.py::test_a_prediction_that_is_not_met_and_the_way_back`, `test_requirement_gaps.py::test_v02_a_test_whose_conditions_did_not_hold_is_invalid` (תנאי שלא התקיים, ערוץ חסר, חלון לא יציב) | |
| REQ-V-03 | בכל תוצאה המנטור מחזיר לתחזית שנכתבה | ✓ | `session.py:652-660` (`result_arrived` / "התחזית טרם אומתה"), `A-INTERVENE.yaml` (`back_to_prediction`) · `test_flow_faults.py::test_exp4_two_paths_on_the_same_record_get_different_feedback` | |
| REQ-V-04 | סתירה בין מקורות פותחת סבב בירור; אפשר לסיים ב"המידע לא מספיק" | ✓ | `session.py:478-480` ("אותו ערוץ, אותו רגע, ואז הערך"), `session.py:482` (`do_recheck`), `session.py:738` · `test_flow_faults.py::test_exp4_two_paths_...`, `test_flow_faults.py::test_exp3_an_open_ending_with_the_missing_reading_goes_to_the_teacher` | |
| REQ-C-01 | מסקנה עם מספרים ויחידות שמצביעה על שורות בטבלה | ✓ | `session.py:688-708` · `test_flow.py::test_a_conclusion_needs_numbers_units_and_rows_and_transfer_gets_one_more_try` | |
| REQ-C-02 | שאלת העברה; "התרגיל הושלם" רק אחרי תשובה מנומקת | ✓ | `flow/session.py` (`do_transfer`: מתקבלת רק תשובה מנומקת; מהניסיון השני התראה למורה ב־`flow/teacher.py`, `card`) · `test_flow.py::test_a_conclusion_needs_numbers_units_and_rows_and_transfer_needs_a_reason` | |
| REQ-C-03 | סיום מסויג תקין ("זיהיתי חריגה… חסרה לי קריאה…") | ✓ | `session.py:738-746` (`end_open`), `session.py:709-717` (`overclaim`) · `test_flow.py::test_ending_with_missing_information_is_a_proper_end`, `test_flow_faults.py::test_exp4_recheck_at_another_moment_then_a_qualified_conclusion` | |
| REQ-C-04 | בסוף נשמרים פתרון, שלושה חלונות, פעולה, העברה, וצפייה חוזרת בתחזית, גרף ומסקנה | ✓ | `session.py` (`to_doc`), `Workbench.tsx` (`Ended`: התחזית, הבדיקה, התוצאה, המסקנה וההעברה; הגרף והטבלה נשארים) · `test_flow.py::test_a_session_survives_a_restart`, `tests/e2e/workbench.cjs` (״התחזית שכתבתם״ במסך הסיום) | |
| REQ-G-01 | המנטור שואל לפי מה שהתלמיד עשה; שני תלמידים מקבלים שאלות שונות | ✓ | `session.py:137-152`, `session.py:166-174` · `test_flow_faults.py::test_exp4_two_paths_on_the_same_record_get_different_feedback`, `test_flow.py::test_the_ai_gateway_rephrases_only_with_the_groups_facts` | |
| REQ-G-02 | טריגרים קבועים: מעבר, קריאה אחת, הצעת בדיקה, תוצאה | ✓ | `A-INTERVENE.yaml` (`triggers`), `session.py` · `test_flow.py::test_a_window_during_the_change_is_refused_...` (`transition_point`), `test_flow.py::test_plans_that_cannot_run` (`test_without_prediction`), `test_requirement_gaps.py::test_g02_fixed_triggers_single_signal_and_result` | "קריאה אחת" מופעל רק בבחירת האותות, לא כשנימוק נשען על קריאה אחת |
| REQ-G-03 | שלושה רמזים מדורגים | ✓ | `session.py:812-822`, `A-INTERVENE.yaml` (`hints`: אירוע ← שני חלונות ← משתנה אחד) · `test_flow.py::test_hints_follow_the_quota_and_the_gap` | |
| REQ-G-04 | המנטור ממתין לביצוע בפועל לפני שאלה על תוצאה | ✓ | `session.py:321-323,352-353` (הכרעה רק בחלון אחרי `test.run`) · `test_flow.py::test_a_verify_window_must_follow_the_test` | |
| REQ-G-05 | כשמידע חסר, המנטור מציין איזו מדידה דרושה | ✓ | `session.py` (אותות חסרים בשמם, סיבת הדחייה), `tests_plan.py` (״חסר …״ בשם הערוץ) · `test_requirement_gaps.py::test_g05_missing_information_names_the_measurement` | |
| REQ-R-01 | מסך מורה לכל עמדה: שלב, השאלה לתלמיד, תשובות, מדידות, פעולות ורמזים | ✓ | `flow/teacher.py:256-312` (`card`), `flow/teacher.py:315` (`detail`), `FlowTeacher.tsx` · `test_flow_teacher.py::test_the_card_and_the_timeline_show_the_early_mark_and_the_correction`, `test_the_live_screen_the_actions_and_the_csv_through_the_api` | |
| REQ-R-02 | מראה של מסך התלמיד, רמז נוסף, "עצרו והסבירו" | ✓ | `app.py` (`/api/teacher/flows/{fid}/mirror`, גם `/api/teacher/sessions/{sid}/mirror`), `Workbench.tsx` (`mirror`: צפייה בלבד), `FlowTeacher.tsx` (״👁 מה הקבוצה רואה עכשיו״), `flow/teacher.py` (pause, hint) · `test_group_management.py::test_the_teacher_mirrors_the_group_screen_without_the_tablet_token`, `test_flow_teacher.py::test_stop_and_explain_holds_the_run_and_the_test` | |
| REQ-R-03 | הפעלת אירוע, תרחיש בדיקה נוסף, וסיום "הסיבה טרם אומתה" | ✓ | `app.py:1909`, `flow/teacher.py:380-389,436-462` · `test_flow_scenarios.py::test_a_simulation_scenario_changes_a_control_and_the_group_tests_again`, `test_flow_teacher.py::test_the_teacher_ends_with_missing_information_...`, `test_flow_faults.py::test_exp3_the_teacher_card_waits_for_the_event` | |
| REQ-R-04 | ציר זמן לסגירה, כולל טעויות ותיקונים | ✓ | `flow/teacher.py:213-240` (`timeline`, early/correction) · `test_flow_teacher.py::test_the_card_and_the_timeline_show_the_early_mark_and_the_correction` | |
| REQ-R-05 | הערכה של ארבע יכולות עם ניקוד לכל אחת | ✓ | `abilities.py:181-200`, `flow/teacher.py:244-252` · `test_flow_teacher.py::test_abilities_as_a_rubric_confirmed_and_locked`, `test_flow.py::test_the_whole_loop_of_exercise_1` | |
| REQ-R-06 | שלושה זרמי מידע נשמרים בנפרד | ✓ | `session.py:133-135` (`by`, `origin`), `flow/teacher.py:203-210` (`_stream`) · `test_flow_teacher.py::test_the_card_and_the_timeline_show_the_early_mark_and_the_correction` (בודק זרמים) | |
| REQ-R-07 | הכנת שיעור: כרטיס ניסוי, שיוך לעמדה, מקור "סימולציה", בדיקה שהגרפים ריקים והתחזית פתוחה | ✓ | `app.py` (`_inquiry_preview`: `ready`, חמש בדיקות על קבוצה חדשה), `PrepInquiry.tsx` (״בדיקת מוכנות לפני השיעור״) · `test_requirement_gaps.py::test_r07_every_exercise_is_ready_before_the_lesson`, `test_flow_teacher.py::test_the_prep_page_of_an_inquiry_exercise` | |
| REQ-W-01 | עבודה בזוגות עם תפקידים, והחלפת תפקידים לפני האימות | ✓ | `flow/session.py` (`roles`, `do_swap_roles`, חסימת מדידת האימות עד ההחלפה), מודול `pair_roles` ב־`content/modules.yaml`, `app.py` (`_with_names`: השמות מרשימת הכיתה, ברשומה רק מזהים), `Workbench.tsx` (`Roles`, `.wb-swap`) · `test_pair_roles.py` (4 מבחנים), פרק 4 בסרטון ההדרכה | |
| REQ-W-02 | תג מקור קבוע ומזהה הרצה במסך התלמיד | ✓ | `Workbench.tsx:97-98`, `session.py:67,1049` (`alias`) · `tests/e2e/workbench.cjs:25` (קורא את `.wb-run`) | |
| REQ-D-01 | קובץ הדגמה: מזהה הרצה, זמן, זרמים, יומן אירועים נפרד ורשומת ייחוס | ◐ | `run/sources.py` (`RecordingSource`), `ingest.py` · `test_run_engine.py::test_a_recording_on_the_same_interface`, `test_flow_records.py::test_ex03_the_record_tells_how_old_the_speed_reading_was` | `RecordingSource.reference` מחזיר תמיד None (אין עמודות של מכשיר ייחוס), ואין קובץ יומן אירועים נפרד: היומן נבנה רק מפעולות |
| REQ-D-02 | לתלמיד רק מה שנפתח עד הצעד; למורה בדיעבד: מקור כל קריאה, מתי ולמה | ✓ | `session.py:1023-1096`, `flow/teacher.py:97-193` · `test_flow.py::test_the_information_wall_of_the_student_view`, `test_flow_faults.py::test_exp3_the_independent_source_...` (שורה 86-87) | |
| REQ-L-01 | עמדה פיזית: אותו רצף עם אמצעי הפעלה ואימות מהנתונים | — | `session.py:89` ("עמדה חיה עוד לא נתמכת בשלד"); docs/23 "לאחר מכן (לא בהיקף)" | |

## איך נבדק

כל שורה נבדקה בקריאה של הקוד ושל המבחן שמכסה אותה, ולא רק לפי שמות. שלוש הכרעות נבדקו שוב בנפרד: אין נקודת קצה `/mirror`, אין תפקידים בקבוצה (`members` בלבד), ושאלת ההעברה מתקבלת בניסיון השני (`do_transfer`, `accepted = good or transfer_tries >= 2`).
