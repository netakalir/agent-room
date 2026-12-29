---
title: "ADR 0004: image אחד ל-backend"
tags: [agent-room, adr, docker]
last_updated: 2026-12-27
status: accepted
---

# ADR 0004: image אחד ל-backend

**החלטה:** ‏`api` ו-`worker` נבנים כ-image אחד (`agent-room-backend`), ורצים כשני containers עם פקודה שונה.

## הקשר
- ‏`api` ו-`worker` הם חבילת Python אחת (`backend/`), עם אותו קוד ואותן תלויות.
- image הוא החבילה, ו-container הוא תהליך שרץ ממנה. ההפרדה בין התהליכים קורית ברמת ה-container.

## למה
- אין כפילות: שני images היו מכילים כמעט אותו דבר.
- שניהם תמיד באותה גרסה, כך שה-`api` וה-`worker` לא יכולים לרוץ בגרסאות שונות.
- בנייה אחת ב-CI ופחות מקום בדיסק.
- אפשר עדיין להגדיל כל אחד בנפרד, למשל כמה workers ו-`api` אחד.

## מתי נפצל
- כשלאחד מהם יהיו תלויות כבדות שלשני אין (למשל דפדפן או ספריות ML ב-worker).
- כשיהיו דרישות אבטחה שונות לכל תהליך.

ראו גם: [[0001-stack-choice]], ‏[[0002-local-env-8gb]]
