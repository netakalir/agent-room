---
title: יומן
tags: [agent-room, log]
last_updated: 2026-12-31
---

# יומן פעולות

## 2026-12-21
- **session** — סשן תכנון: מחקר שוק, בחירת stack, בדיקת חומרה (A18 Pro, 8GB). ← [[2026-12-21]]
- **decision** — נוספו [[0001-stack-choice]], [[0002-local-env-8gb]], [[0003-market-positioning]]
- **concept** — נוסף [[containers-vs-vms]]
- **backlog** — נוצר בקלוג ראשוני: 8 אפיקים, 33 טיקטים
- **jira** — הבקלוג הועבר ל-Jira, ל-space בשם `AR` (Agent Room): אפיקים AR-1 עד AR-8 (EPIC 0–7) וטיקטים AR-9 עד AR-41. בכותרת של כל טיקט מופיע הקוד המקורי, למשל `[0.1]`.
- **jira** — העבודה חולקה ל-6 ספרינטים של שבוע: S1 סביבה (AR-9–15) · S2 סוכן ראשון ושלד API (AR-16–21) · S3 ‏API ו-Temporal (AR-22–27) · S4 ‏grid (AR-28–32) · S5 אישור אנושי ו-MCP (AR-33–36) · S6 ‏Gmail ותצפית (AR-37–41)
- **personas** — נוספו שלוש פרסונות ([[michal-clinic-owner]], ‏[[avi-teacher]], ‏[[noa-recruiter]]) והצלבה ביניהן ([[synthesis]]). המסקנה המרכזית: המוצר הוא "צוות עובדים שמבקש אישור", ואישור אנושי הוא הליבה שלו
- **repo** — נכתב `CLAUDE.md` ל-repo (`repo-template/`): זרימת עבודה לטיקט, ‏Git, ‏commits, בדיקות, גבולות, ‏CR כפול, פורמט צבעוני לבקשות, ותיעוד. נוספו שני סוכני CR (`repo-template/claude-agents/`, יועברו ל-`.claude/agents/` ב-AR-11)
- **concept** — נוסף [[git-workflow]]

## 2026-12-23 — 2026-12-27
- **repo** — `CLAUDE.md` תורגם לאנגלית (שיחה עם נתנאל בעברית). נוסף כלל: אין הערות בקוד בכלל. מבנה התיקיות פושט ל-`backend/` (חבילת Python אחת: `api` ו-`worker` כשתי נקודות כניסה) ו-`web/`
- **jira** — AR-10, ‏12, ‏20, ‏24 ו-28 עודכנו לנתיבים החדשים. ה-`DoD` בכל 33 הטיקטים הוא עכשיו רשימת checkboxes אמיתית
- **decision** — נוסף [[0004-single-backend-image]]: ‏image אחד ל-backend. ‏AR-41 עודכן בהתאם
- **product** — נכתב [[prd-mvp]]: ‏MVP גנרי, הסוכן רק קורא ומכין, חיבורים לפי סוכן, טריגר לפי זמן, אפליקציית Android קודם, 3 תבניות. הוצע [[0005-mobile-flutter]]
- **decision** — [[0006-free-hosting]]: עיקרון של כלים חינמיים. ‏Kotlin+Compose הומלץ על ידי מועצה, בתנאי של ספייק. ‏[[0005-mobile-flutter]] עדיין פתוח
- **env** — 2026-12-27, ‏AR-9 `[0.1]`: הותקנו `Homebrew` ו-`OrbStack` 2.3.2. מגבלת הזיכרון ל-VM נקבעה ל-3072 MiB (`orb config set memory_mib 3072`). ‏`docker run hello-world` ו-`docker compose version` עובדים, ו-`docker context show` מחזיר `orbstack`
- **repo** — 2026-12-28, ‏AR-10: מוזג PR 1 של `netakalir/agent-room` (ציבורי, `main` מוגן). נוספו [[monorepo-and-branch-protection]] ו-[[2026-12-28]]
- **repo** — 2026-12-28, ‏AR-11 ו-AR-42: `CLAUDE.md` נבדק עם סוכן חדש, ושלוש סתירות תוקנו (PR 2)

## 2026-12-29
- **sprint 1** — הספרינט התחיל (27/12–3/1). ‏AR-9 הושלם: ‏`OrbStack` מותקן, ‏`docker run hello-world` עובד, ה-context הוא `orbstack`
- **decision** — נוסף [[0007-agent-team]]: צוות של שישה סוכנים (`planner`, `builder`, `designer`, `tester`, `bug-hunter`, `architect`), ‏merge אוטומטי דרך gates, reviewers על Gemini, ה-wiki עובר ל-repo. ל-[[0005-mobile-flutter]] נוספה הערה שההחלטה לא הוכרעה
- **repo** — AR-44: ה-wiki עבר ל-`docs/wiki/` ב-repo (PR 3). ב-vault נשארו רק `raw/` ו-symlink
- **env** — AR-12: ‏`backend/pyproject.toml` עם `uv`, ‏Python 3.12, ‏`ruff` ו-`pytest`. ‏`ruff` נוסף ל-`pre-commit`. נוסף [[python-tooling-uv]]

## 2026-12-30
- **repo** — AR-12 מוזג (PR 4). ענפים ב-GitHub לא נמחקים יותר אחרי merge. נפתחו AR-45 (‏`release-please`) ו-AR-46 (בדיקת imports בין `api` ל-`worker`)
- **ci** — AR-15: ‏`ci.yml` עם `lint`, ‏`test` ו-`secrets`, ‏actions נעולים לפי SHA. נוסף [[ci-github-actions]]
- **agents** — AR-43: נבנתה תשתית צוות הסוכנים ב-PRs נפרדים (AR-48, ‏AR-50 עד AR-54). אף סוכן עוד לא רץ. נוספו [[agent-team]] ו-[[2026-12-30]]

## 2026-12-31
- **agents** — AR-55: לסוקרי `Gemini` נוספו מגבלת זמן, מודל חלופי, רישום ושם המודל בגוף הסקירה. נפתחו AR-56 עד AR-58; הוחלט שאישור בעלים יידרש רק לנושאים רגישים ([[0007-agent-team]], [[agent-team]])
