---
title: "ADR 0002: סביבה מקומית על 8GB"
tags: [agent-room, adr, docker]
last_updated: 2026-12-21
status: accepted
---

# ADR 0002: סביבה מקומית על 8GB

**החלטה:** `OrbStack` במקום `Docker Desktop`, ולא כל רכיב רץ ב-Docker.

## הקשר
החומרה: Apple A18 Pro (`arm64`), ‏8GB RAM, ‏346GB פנויים בדיסק. ה-RAM הוא צוואר הבקבוק.

## איפה כל רכיב רץ
| רכיב | איפה |
|---|---|
| `Temporal` | ‏`temporal server start-dev` (CLI, בלי Docker) |
| `Postgres` | container יחיד ב-`OrbStack` |
| `Langfuse` | ענן, שכבה חינמית (self-hosted צורך 2–4GB) |
| `FastAPI`, `SvelteKit` | נייטיב על ה-Mac בזמן פיתוח |

הצריכה המקומית הצפויה: בערך 1–1.5GB.

## מגבלות ידועות
- הבדלי `arm64` מול `x86`: ה-images לפריסה ייבנו ל-`linux/amd64`
- אין GPU בתוך containers
- הרשאות קבצים ב-bind mounts
- ‏`OrbStack` חינמי לשימוש לא מסחרי בלבד

ראו גם: [[containers-vs-vms]]
