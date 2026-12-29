---
title: "ADR 0005: Flutter לאפליקציה"
tags: [agent-room, adr, mobile]
last_updated: 2026-12-29
status: proposed
---

# ADR 0005: Flutter לאפליקציה

> ⚠️ **לא הוכרע (2026-12-29):** ‏spike פתוח בין Flutter ל-Kotlin + Compose. אין להתייחס ל-ADR הזה כהחלטה סופית.

**החלטה (מוצעת):** ‏Flutter (שפת Dart) לאפליקציית Android ולגרסת ה-web, במקום `SvelteKit`.

## הקשר
- הוחלט שהטלפון קודם, ושהמכשיר הראשון הוא Android.
- נועה צריכה grid על מסך גדול.
- המטרה היא ללמוד טכנולוגיה חדשה.

## למה Flutter
- קוד אחד ל-Android, ל-web, ובעתיד גם ל-iOS
- שפה חדשה (Dart) ופרדיגמה חדשה (widgets, הכל קוד)
- Claude כותב Flutter טוב, והאקוסיסטם בוגר

## חלופות
- **React Native + Expo:** ‏TypeScript ו-React מוכרים מדי, ולכן פחות למידה
- **Kotlin native:** רק Android, ו-web היה דורש קוד נפרד

## השלכות
- `SvelteKit` יוצא מה-stack (עדכון ADR 0001 ו-`CLAUDE.md`)
- בדיקות על הטלפון האמיתי ולא על אמולטור, בגלל ה-8GB
- ‏e2e: ‏`integration_test` של Flutter במקום Playwright, או Patrol
- נדרש Android SDK על ה-Mac
