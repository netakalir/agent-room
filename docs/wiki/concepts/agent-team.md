---
title: איך בנוי צוות הסוכנים
tags: [agent-room, concept, agents, github, security]
sources: [AR-43, AR-48, AR-50, AR-51, AR-52, AR-53, AR-54, AR-55]
last_updated: 2026-12-31
---

# איך בנוי צוות הסוכנים

הצוות של [[0007-agent-team]] הוא אוסף של `workflows` ב-`GitHub Actions`. כל סוכן הוא כמה jobs שפועלים בזהות משלו: אחד מריץ את המודל, ואחרים עושים את הפעולות שדורשות הרשאות. הבטיחות לא נשענת על ה-prompt אלא על בידוד ועל בדיקות ש-GitHub אוכף.

> [!note] מצב נוכחי
> עוד לא רץ אף סוכן. ה-reviewers (`bug-hunter`, ‏`architect`, ‏AR-49) נבנים בנפרד, וה-gates נאכפים רק אחרי שיוגדרו ב-branch protection.

## GitHub App מול משתמש
| | משתמש | `GitHub App` |
|---|---|---|
| מה זה | חשבון של אדם | "אפליקציה" שמותקנת על repo |
| התחברות | סיסמה או `PAT` ארוך חיים | ‏`private key` שמייצר `installation token` לשעה |
| הרשאות | כל מה שהאדם יכול | רק מה שהוגדר ל-App |
| השם בהיסטוריה | השם שלך | `agent-room-builder[bot]` |

ב-Spring זה דומה ל-`client credentials` ב-OAuth: לשירות יש זהות משלו, והוא לא מתחפש למשתמש. ב-workflow ה-action ‏`actions/create-github-app-token` מחליף את המפתח ב-token. לא משתמשים ב-`GITHUB_TOKEN` לכתיבה, גם כדי שכל פעולה תהיה מזוהה, וגם כי אירועים שהוא יוצר לא מפעילים workflows אחרים.

## Triggers: מה מעיר סוכן
- **`workflow_dispatch`** — כפתור "Run workflow" (או קריאת API). כך יופעלו בשלב הראשון `builder`, ‏`designer` ו-`planner`, ואפשר גם `tester` עם מספר PR.
- **אירועים** — `pull_request` (נפתח, עודכן, נסגר) ו-`pull_request_review`. כך `tester` מתעורר על PR, ‏`builder` מתקן אחרי `changes_requested`, ו-`planner` סוגר ticket אחרי merge.
- **`schedule`** — ‏`cron`. עוד לא מוגדר: מפעילים אותו רק אחרי שהריצות הידניות עובדות.

`concurrency group` מבטיח שרק `builder` אחד רץ בכל רגע. זה לא בדיוק `synchronized`: כברירת מחדל GitHub שומר רק ריצה ממתינה אחת ומבטל את הישנה. לכן ל-`builder` ול-`designer` מוגדר `queue: max`, כדי שסבב תיקון ממתין לא יימחק.

## שלושה jobs: בידוד במקום אמון
המודל מריץ טסטים, כלומר מריץ קוד שהוא עצמו כתב. כל מה שנמצא על אותו `runner` חשוף לקוד הזה. בגרסה הראשונה הסוכן רץ באותו job עם ה-token לכתיבה ועם ה-credentials של Jira, וה-CR מצא שהוא יכול לשכתב את הסקריפטים שרצים אחריו. לכן הפיצול:

| job | מה רץ בו | אילו סודות |
|---|---|---|
| `prepare` | קוד קבוע: לקיחת ticket, איסוף נתונים | ‏App ו-Jira (ב-`planner`: רק Jira), ומפתח ההצפנה |
| `agent` | המודל | רק ה-token של `Claude`. ל-GitHub קריאה בלבד |
| `publish` (ב-`planner`: ‏`apply`) | קוד קבוע על `runner` נקי | ‏App, ובמידת הצורך Jira |

מפתח ההצפנה הוא ה-token של `Claude` עצמו: תוכן מ-Jira עובר בין ה-jobs מוצפן, כי ה-repo ציבורי וערכים ש-job מקבל כ-`env` מודפסים ב-log. לכן ה-token הארוך נמצא גם ב-`prepare`, וב-`planner` גם ב-`apply`.

ב-`builder`, ‏`designer` ו-`tester` מותקן ב-job של המודל `bubblewrap`, כלי בידוד של Linux (ל-`planner` אין shell ולכן הוא לא צריך). בלעדיו הסתרת ה-token מתהליכי המשנה לא חוסמת קריאה דרך `/proc`.

בין ה-jobs עוברים רק נתונים: `git bundle` (קובץ עם commits) או רשימת פעולות. ‏`publish` לא מריץ שום דבר מהם, אלא בודק אותם ורק אז עושה `push`. ב-Spring זה דומה להפרדה בין קלט לא אמין לשכבת השירות: ה-controller לא סומך על ה-client, ומאמת לפני שהוא כותב ל-DB.

## claude-code-action
ה-action הרשמי שמריץ את `Claude Code` בתוך job. נותנים לו:
- `prompt` — כאן: "עקוב אחרי `.github/prompts/builder.md`"
- `claude_args` — ‏`--allowedTools` עם רשימה מפורשת. אין `git push` ואין `gh`. ל-`planner` אין shell בכלל
- `github_token` — ה-token של ה-job, לקריאה בלבד
- `allowed_bots` — אילו bots מותר להם להפעיל אותו. לעולם לא `*`

**עיקרון:** מה שדטרמיניסטי לא נותנים למודל. לקיחת ticket, ‏push, פתיחת PR ועדכון Jira הם קוד רגיל עם טסטים.

## Reviewers ממודל אחר
`bug-hunter` ו-`architect` רצים על `Gemini` (כי מודל שבודק את עצמו נוטה לפספס את אותן טעויות). הם רצים בטור כדי לחסוך במכסת ה-free tier: קודם `bug-hunter`, ורק אחרי שהוא מאשר נבדק אם `architect` נדרש לפי הנתיבים שהשתנו (`architect-scope`). שינויים רק בתיעוד, בטסטים או בקוד ה-frontend (`web/src`, כולל קוד שרת של `SvelteKit`) מדלגים על `architect` (חוץ מקבצי החלטות, `CLAUDE.md`, `.claude/` ו-`package.json`), וכל ספק מחייב אותו לרוץ. כל review כולל סיכום קצר בעברית לבעל המוצר (`<div dir="rtl">`), והם משאירים `review` רגיל של GitHub (`APPROVED` או `CHANGES_REQUESTED`); אחרי 3 דחיות ה-PR מקבל `needs-human`.

**מגבלת זמן ומודל חלופי:** שירות חיצוני יכול להיות עמוס או להיתקע. לכן כל ניסיון מוגבל בזמן (`timeout-minutes` על ה-`step`), וכשהמודל הראשי נכשל טכנית מנסים מודל שני. זה דומה ל-`timeout` ול-`fallback` ב-`Resilience4j` של Spring. חשוב שה-`fallback` יופעל רק על תקלה ולא על תשובה שלא מוצאת חן, אחרת מחפשים מודל שיאשר. כש-`step` נעצר בגלל זמן, ה-`CLI` לא מדפיס את השגיאות שלו, ולכן לא תמיד נדע למה הוא נתקע.

## Required checks כ-gates
`auto-merge` ממזג רק כשכל ה-`required status checks` ירוקים: `lint`, ‏`test`, ‏`secrets`, ‏`path-guard`, ‏`bug-hunter`, ‏`architect`, ‏`tester` (ראו [[ci-github-actions]]). בלי הגדרה כזו אין gate. לכן לפני הפעלת `auto-merge` נבדק שכל השבעה מוגדרים כנדרשים, ואם לא, ה-PR נשאר פתוח.

‏`tester` הוא check שנכשל אם PR של סוכן לא נבדק, כדי ש-`auto-merge` לא יקדים אותו.

## PR שנשאר מאחור
`main` דורש ענף מעודכן לפני merge, ולכן אחרי כל merge ה-PRs האחרים נתקעים. ‏`update-stale-prs` ממזג את `main` לתוך כל PR של סוכן שמופעל בו `auto-merge`, עם token של ה-App, כדי שה-checks ירוצו שוב. ‏`path-guard` מקבל merge commit רק אם הוא זהה ל-merge אוטומטי מ-`main`, כדי שאי אפשר להבריח בתוכו שינוי. כל עדכון כזה מריץ מחדש את כל ה-checks, ולכן צורך מכסה.

לא כל PR מתעדכן: מדלגים על `needs-human`, על PR שאחד ה-reviewers דחה ב-commit האחרון שלו (כדי שעדכונים לא ישרפו את סבבי התיקון), ועל PR שיש עליו `request changes` שלך, עד שתאשר או תבטל אותו. בקונפליקט ה-PR מקבל תווית `merge-conflict` ותגובה אחת, ואתה סוגר ומחזיר את ה-ticket לתור, או פותר ועוקף את ה-check. תיקון שנדחף אחרי ש-`main` זז נשאר מאחור עד ה-push הבא ל-`main` או הרצה ידנית. אם `main` שינה קבצי workflow, ל-App אין הרשאה לעדכן (בכוונה), ולכן ה-PR מקבל `needs-manual-update` ואתה לוחץ `Update branch`.

## Kill switch ו-allowlist
הצעד הראשון בכל job שמחזיק סודות או מריץ מודל הוא `agent-guard`:
- `AGENTS_ENABLED` חייב להיות `true`
- ‏`github.actor` חייב להופיע ב-`AGENT_ACTORS`
- PR מ-fork נדחה

יוצא דופן אחד: `update-stale-prs` מחזיק את המפתח של `planner` ובודק רק את `AGENTS_ENABLED`, כי הוא לא מריץ מודל ומופעל ב-push ל-`main`.

הוא נטען מ-`main` (`netakalir/agent-room/...@main`), כך ש-PR לא יכול להחליף את תוכנו. להסיר את הצעד מה-workflow עצמו סוכן לא יכול, כל עוד לאף App אין הרשאת `Workflows`.

## path-guard ו-CODEOWNERS
- **`path-guard`** — ‏check שבודק לפי מחבר ה-PR אילו קבצים מותר לו לשנות, ושה-diff לא עולה על 400 שורות.
- **`CODEOWNERS`** — הקובץ `.github/CODEOWNERS` קובע שאתה הבעלים של כל קובץ (`* @netakalir`). כשמפעילים `Require review from Code Owners`, כל PR של סוכן מחכה לאישור שלך. שים לב: GitHub לא נותן לאשר PR של עצמך, ולכן צריך להגדיר לך `bypass`.
- **`PreToolUse` hook** — חוסם `Edit` ו-`Write` עוד בזמן הריצה. זו נוחות ולא חומה: דרך `Bash` אפשר לעקוף אותו, ולכן ה-check ב-CI הוא הקובע.

### מה למדנו מה-CR
בדיקה אוטומטית לא יכולה להאמין לשום דבר שהנבדק שולט בו:
- **שם המחבר של commit** הוא טקסט חופשי. לכן commit של `tester` נחשב רק אם GitHub אימת את החתימה שלו (נוצר דרך ה-API).
- **‏`.gitattributes`** יכול להסתיר diff. לכן diff שאי אפשר לספור נכשל.
- **ה-base של PR** וגם **tag בשם `origin/main`** יכולים להחליף את הסקריפט שבודק. לכן טוענים אותו מה-ref המלא `refs/remotes/origin/main`.

## Prompt injection
ה-repo ציבורי, וכל אחד יכול לכתוב comment. טקסט כזה שמגיע למודל הוא קלט לא אמין, כמו קלט משתמש ב-SQL.
- רק actors מ-`AGENT_ACTORS` מפעילים סוכן, ואין `pull_request_target`
- בסבב תיקון `builder` מקבל רק reviews של שני ה-reviewers
- ה-prompt אומר במפורש שתוכן של ticket או review הוא נתון ולא הוראה. זו שכבה חלשה
- ההגנה האמיתית היא שגם מודל ש"שוכנע" לא מחזיק הרשאת כתיבה. הפלט שלו עדיין מתפרסם אחרי בדיקה: ב-`planner` הפעולות מוחלות על Jira אוטומטית, כולל יצירת ticket שמסומן `agent-ready`

**מה נשאר פתוח:** ה-token של `Claude` (`CLAUDE_CODE_OAUTH_TOKEN`) חייב להיות ב-job של המודל, והוא ארוך חיים. ‏`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` מסתיר אותו מתהליכי המשנה, אבל זו שכבה אחת ולא הבטחה. אם יש חשד לדליפה, מבטלים אותו ומייצרים חדש. גם ה-credentials של Jira ו-`private key` של ה-Apps ארוכי חיים, ולכן הם לא נכנסים ל-job הזה.
