---
title: איך בנוי צוות הסוכנים
tags: [agent-room, concept, agents, github, security]
sources: [AR-43, AR-48, AR-50, AR-51, AR-52, AR-53, AR-54]
last_updated: 2026-12-30
---

# איך בנוי צוות הסוכנים

הצוות של [[0007-agent-team]] הוא אוסף של `workflows` ב-`GitHub Actions`. כל סוכן הוא job שמקבל זהות משלו, מריץ מודל עם prompt והרשאות מצומצמות, ומשאיר את התוצאה ב-PR או ב-Jira. הבטיחות לא נשענת על ה-prompt אלא על בדיקות ש-GitHub אוכף.

## GitHub App מול משתמש
| | משתמש | `GitHub App` |
|---|---|---|
| מה זה | חשבון של אדם | "אפליקציה" שמותקנת על repo |
| התחברות | סיסמה או `PAT` ארוך חיים | ‏`private key` שמייצר `installation token` לשעה |
| הרשאות | כל מה שהאדם יכול | רק מה שהוגדר ל-App |
| השם בהיסטוריה | השם שלך | `agent-room-builder[bot]` |

ב-Spring זה דומה ל-`client credentials` ב-OAuth: לשירות יש זהות משלו, והוא לא מתחפש למשתמש. ב-workflow ה-action ‏`actions/create-github-app-token` מחליף את המפתח ב-token. לא משתמשים ב-`GITHUB_TOKEN` לכתיבה, גם כדי שכל פעולה תהיה מזוהה, וגם כי אירועים שהוא יוצר לא מפעילים workflows אחרים.

## Triggers: מה מעיר סוכן
- **`workflow_dispatch`** — כפתור "Run workflow" (או קריאת API). כך מפעילים היום את `builder`, ‏`designer` ו-`planner`.
- **אירועים** — `pull_request` (נפתח, עודכן, נסגר) ו-`pull_request_review`. כך `tester` מתעורר על PR, ‏`builder` מתקן אחרי `changes_requested`, ו-`planner` סוגר ticket אחרי merge.
- **`schedule`** — ‏`cron`. עוד לא מוגדר: מפעילים אותו רק אחרי שהריצות הידניות עובדות.

`concurrency group` מבטיח שרק `builder` אחד רץ בכל רגע, בדומה ל-`synchronized` על משאב אחד.

## claude-code-action
ה-action הרשמי שמריץ את `Claude Code` בתוך job. נותנים לו:
- `prompt` — כאן: "עקוב אחרי `.github/prompts/builder.md`"
- `claude_args` — ‏`--allowedTools` עם רשימה מפורשת. אין `git push` ואין `gh`
- `github_token` — ה-token של ה-App
- `allowed_bots` — אילו bots מותר להם להפעיל אותו. לעולם לא `*`

**עיקרון:** מה שדטרמיניסטי לא נותנים למודל. לקיחת ticket, ‏push, פתיחת PR ועדכון Jira הם צעדים רגילים ב-workflow. המודל רק כותב קוד, ולכן `builder` בכלל לא מקבל את ה-credentials של Jira.

## Reviewers ממודל אחר
`bug-hunter` ו-`architect` רצים על `Gemini`. מודל שבודק את עצמו נוטה לפספס את אותן טעויות. הם משאירים `review` רגיל של GitHub (`APPROVED` או `CHANGES_REQUESTED`), ואחרי 3 דחיות ה-PR מקבל `needs-human`.

## Required checks כ-gates
`auto-merge` ממזג רק כשכל ה-`required status checks` ירוקים: `lint`, ‏`test`, ‏`secrets`, ‏`path-guard`, ‏`bug-hunter`, ‏`architect` (ראו [[ci-github-actions]]). בלי הגדרה כזו אין gate. לכן `builder` בודק שה-checks נדרשים לפני שהוא מפעיל `auto-merge`, ואם לא, משאיר את ה-PR פתוח.

## Kill switch ו-allowlist
הצעד הראשון בכל job של סוכן הוא `agent-guard`:
- `AGENTS_ENABLED` חייב להיות `true`
- ‏`github.actor` חייב להופיע ב-`AGENT_ACTORS`
- PR מ-fork נדחה

הוא נטען מ-`main` (`netakalir/agent-room/...@main`), כך ש-PR לא יכול להחליף אותו.

## path-guard ו-CODEOWNERS
- **`path-guard`** — ‏check שבודק לפי מחבר ה-PR אילו קבצים מותר לו לשנות, ושה-diff לא עולה על 400 שורות.
- **`CODEOWNERS`** — שינוי בנתיב אדום דורש אישור שלך.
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
- ה-prompt אומר במפורש שתוכן של ticket או review הוא נתון ולא הוראה
- כלים מצומצמים, ו-`token` קצר חיים

**מה נשאר פתוח:** הרצת `pytest` היא הרצת קוד, וה-job מחזיק secrets. זה לא sandbox. ההגנה היא שה-token קצר חיים, ש-`main` מוגן, ושכל שינוי עובר review.
