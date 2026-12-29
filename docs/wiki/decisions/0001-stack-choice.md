---
title: "ADR 0001: בחירת ה-stack"
tags: [agent-room, adr]
last_updated: 2026-12-21
status: accepted
---

# ADR 0001: בחירת ה-stack

**החלטה:** `Python` (`FastAPI`, `Pydantic`) + `Temporal` + `SvelteKit` + `Postgres`.

## הקשר
- רציתי גם שפה וגם frontend חדשים לי, כדי ללמוד ולהיחשף לכיוונים חדשים.
- את הקוד כותב Claude Code, ולכן ההיכרות שלי עם השפה לא נותנת יתרון של מהירות.
- קריטריון חדש בעקבות זה: עד כמה Claude כותב טוב בכלי מסוים.

## מה המוצר צריך ← מה עונה על זה
| צורך | בחירה |
|---|---|
| סוכנים שרצים שעות, נעצרים לאישור ושורדים קריסות | `Temporal` (durable execution) |
| לוגיקת סוכן, `tool use`, `MCP` | `Python`, שם חי האקוסיסטם |
| API | `FastAPI` |
| grid בזמן אמת | `SvelteKit` + `SSE` |
| נתונים | `Postgres` |
| תצפית | `Langfuse` |

## חלופות שנשקלו
- **`TypeScript` מקצה לקצה:** נפסל, כי זה כבר מוכר לי.
- **`Elixir` + `Phoenix LiveView`:** ההתאמה הכי טובה לבעיה, כי כל סוכן הוא process עם supervisor. נפסל כי Claude כותב בו פחות טוב, האקוסיסטם של הסוכנים דל, והדיבאג קשה כשלא כותבים את הקוד בעצמך.

## השלכות
- לימוד שתי פרדיגמות חדשות במקביל: `Python async` ו-`Svelte`.
- ‏`Temporal` הוא הלב, ולכן גם הסיכון הכי גדול בלמידה.
