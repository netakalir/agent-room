---
title: Monorepo והגנה על main
tags: [concept, git, github]
sources: [AR-10]
last_updated: 2026-12-28
---

# `Monorepo` והגנה על `main`

`monorepo` הוא repo אחד שמכיל את כל חלקי המוצר. אצלנו: `backend/`, `web/` ו-`infra/`. שינוי שנוגע בכמה חלקים נכנס ב-PR אחד.

## מבנה ה-backend
- חבילת `Python` אחת (`agent_room`) עם שתי נקודות כניסה: `api` ו-`worker`.
- קוד משותף נמצא ב-`agents/`, ב-`services/` וב-`db/`. ‏`api` ו-`worker` לא מייבאים זה מזה. ← [[0004-single-backend-image]]
- ‏`git` לא שומר תיקייה ריקה, ולכן שמים בה `__init__.py` או `.gitkeep`.

## הגנות
- ‏branch protection: שינוי ל-`main` נכנס רק דרך PR. בחשבון GitHub חינמי זה זמין ל-repo ציבורי.
- בלי דרישת אישור, כי GitHub לא מאפשר לאשר PR של עצמך.
- ‏`pre-commit` עם `gitleaks` סורק את השינויים לפני כל `commit`. אחרי `clone` חדש צריך להריץ `pre-commit install`.

ראו גם: [[git-workflow]]
