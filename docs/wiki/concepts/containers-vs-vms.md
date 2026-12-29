---
title: Containers מול VMs, ו-OrbStack
tags: [concept, docker, orbstack]
sources: [sessions/2026-12-21]
last_updated: 2026-12-21
---

# Containers מול VMs, ו-`OrbStack`

container הוא תהליך Linux מבודד שחולק את ה-kernel של המחשב המארח. VM מריצה kernel משלה. על Mac אין kernel של Linux, ולכן כל כלי Docker מרים VM קטנה, והקונטיינרים רצים בתוכה.

## איך זה עובד
- הליבה מבודדת לכל container את מערכת הקבצים, הרשת ורשימת התהליכים (`namespaces`), ומגבילה לו משאבים (`cgroups`).
- ‏`docker` ב-Mac הוא client ששולח פקודות ל-`dockerd`, שרץ בתוך ה-VM.

## `OrbStack` מול `Docker Desktop`
- נותן ל-VM זיכרון לפי דרישה ומחזיר את מה שהתפנה. ‏`Docker Desktop` תופס נתח קבוע.
- שיתוף קבצים מהיר יותר ב-bind mounts.
- דומיינים אוטומטיים: `*.orb.local`.
- תואם לגמרי לפקודות `docker` ו-`compose`.

## שימושים נוספים
- להריץ DB או כלי בלי להתקין אותם על המחשב
- ‏`supabase start` המקומי
- מכונת Ubuntu ללמידת Linux (`orb create ubuntu dev`)
- ‏sandbox ל-Claude Code
- ‏Kubernetes מקומי ו-Dev Containers

## מגבלות
- `arm64` מול `x86` (‏`Rosetta`, ‏`buildx`)
- אין GPU
- ה-RAM של המחשב עדיין חוסם
- הרשאות ב-bind mounts
- הסביבה המקומית לא זהה ל-production
- קוד סגור ו-Mac בלבד

ראו גם: [[0002-local-env-8gb]]
