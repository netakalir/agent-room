---
title: כלי Python ב-backend — uv, ruff ו-pytest
tags: [agent-room, concept, python, tooling]
sources: [AR-12]
last_updated: 2026-12-29
---

# כלי Python ב-backend: `uv`, `ruff` ו-`pytest`

‏`uv` מנהל את Python ואת התלויות של ה-backend, ‏`ruff` בודק ומעצב קוד, ו-`pytest` מריץ בדיקות. ביחד הם ממלאים את התפקיד ש-Maven, ‏Checkstyle ו-JUnit ממלאים ב-Java.

## ההשוואה ל-Java
| Python | Java/Spring | מה זה עושה |
|---|---|---|
| `pyproject.toml` | `pom.xml` | הגדרת החבילה, התלויות וההגדרות של הכלים |
| `uv.lock` | ל-Maven אין מקבילה. הכי קרוב: lockfile של Gradle, או `package-lock.json` ב-React | הגרסה המדויקת של כל תלות, **כולל התלויות של התלויות**, עם hash. כולם מקבלים בדיוק אותו דבר |
| `.python-version` | `maven.compiler.release` | גרסת השפה (כאן 3.12) |
| `uv sync` | `mvn dependency:resolve` | מתקין ב-`.venv` את כל התלויות לפי ה-lock, וגם את הפרויקט עצמו במצב editable (שינויים בקוד נראים מיד). לא אורז ולא מריץ בדיקות, בניגוד ל-`mvn install` |
| `uv run pytest` | `mvn test` | מריץ את הבדיקות |
| `uv add --dev X` | `<scope>test</scope>` | תלות שנדרשת רק בפיתוח, לא ב-production |
| `ruff check` | Checkstyle / SpotBugs | מוצא בעיות בקוד |
| `ruff format` | Spotless | מעצב את הקוד אוטומטית |

## למה `uv`
- כלי אחד במקום ארבעה (`pyenv`, `pip`, `venv`, `pip-tools`)
- מהיר מאוד (כתוב ב-Rust)
- מתקין בעצמו את גרסת Python הנכונה, כך שלא משנה מה מותקן על המחשב

## `.venv`
סביבה וירטואלית: תיקייה בתוך `backend/` שמכילה את Python ואת התלויות של הפרויקט הזה בלבד. היא לא נכנסת ל-git. ‏`uv run` משתמש בה אוטומטית. ‏`.venv` הוא בעצם ה-classpath של הפרויקט. ההבדל מ-Java: ב-Maven כל הפרויקטים חולקים את התלויות מ-`~/.m2`, וב-Python כל פרויקט מקבל עותק משלו בתוך התיקייה.

## איך זה מחובר לשאר
- `pre-commit` מריץ `ruff check` ו-`ruff format --check` לפני כל commit
- ה-CI (‏AR-15) יריץ את אותן פקודות על כל PR
- ההגדרות של `ruff` ושל `pytest` נמצאות בתוך `pyproject.toml`, ולא בקבצים נפרדים

## פקודות שימושיות
```bash
cd backend
uv sync                  # התקנה
uv run pytest            # בדיקות
uv run ruff check .      # lint
uv run ruff format .     # עיצוב
```
