---
title: CI עם GitHub Actions
tags: [agent-room, concept, ci, github]
sources: [AR-15]
last_updated: 2026-12-30
---

# CI עם GitHub Actions

‏CI (Continuous Integration) מריץ את הבדיקות אוטומטית על כל PR, לפני ה-merge. ב-Agent Room זה גם הבסיס לסוכנים: ה-gates שמאפשרים merge אוטומטי ([[0007-agent-team]]) הם בדיוק ה-jobs האלה.

## המקבילה ל-Jenkins
| GitHub Actions | Jenkins | מה זה |
|---|---|---|
| workflow (`.github/workflows/ci.yml`) | `Jenkinsfile` | ההגדרה, בקובץ YAML בתוך ה-repo |
| `on: pull_request` | webhook / trigger | מתי ה-workflow רץ |
| job | stage שרץ על agent נפרד | יחידת עבודה. jobs רצים **במקביל** על מכונות נפרדות |
| step | step | פקודה אחת או action אחד בתוך job |
| action (`uses:`) | plugin | רכיב מוכן לשימוש, למשל `actions/checkout` |
| runner (`ubuntu-latest`) | agent / node | המכונה שמריצה את ה-job. של GitHub, וחינמית ב-repo ציבורי |

## מה ה-CI שלנו עושה
שלושה jobs, במקביל:
- `lint`: ‏`ruff check` ו-`ruff format --check`
- `test`: ‏`pytest`
- `secrets`: ‏`gitleaks` על כל היסטוריית ה-commits

אם אחד מהם נכשל, ה-PR מסומן באדום.

## איך זה הופך ל-gate
CI לבד רק **מדווח**. כדי שהוא יחסום merge, מגדירים ב-branch protection של `main` את שלושת ה-jobs כ-**required status checks**. משם GitHub לא מאפשר merge עד שכולם ירוקים, גם לא לסוכן.

### שתי מלכודות של required checks
- **check מזוהה לפי השם של ה-job.** אם משנים בעתיד את השם `lint`, ‏`test` או `secrets`, ה-check הישן נשאר required אבל אף job כבר לא מדווח אליו, ו-PRs מחכים לו לנצח. שינוי שם דורש גם עדכון של ה-branch protection.
- **לא שמים `paths:` על workflow שהוא required.** אם ה-workflow לא רץ ב-PR שלא נוגע בנתיבים האלה, ה-check לא מדווח, וה-PR נתקע באותו אופן.

## החלטות אבטחה ב-workflow
- **נעילה לפי SHA:** ‏`uses: actions/checkout@3d3c42e...` ולא `@v7`. את ה-tag ‏`v7` הבעלים של ה-action יכולים להזיז לקוד אחר, למשל אם החשבון שלהם נפרץ. את ה-SHA אי אפשר להזיז. ההערה `# v7.0.1` שליד ה-SHA היא בשביל כלים כמו Dependabot, שמעדכנים את הנעילה.
- **`permissions: contents: read`:** ה-token שה-workflow מקבל יכול רק לקרוא. גם אם action נפרץ, הוא לא יכול לשנות את ה-repo.
- **`pull_request` ולא `pull_request_target`:** ‏PR מ-fork רץ בלי גישה ל-secrets.
- **`--locked`:** אם `uv.lock` לא תואם ל-`pyproject.toml`, ה-CI נכשל במקום לפתור תלויות מחדש.
- **`concurrency`:** ‏push חדש ל-PR מבטל את הריצה הקודמת של אותו PR, כדי לא לבזבז דקות. על `main` ריצות לא מבטלות זו את זו, כדי שלכל commit תהיה תוצאה.
- **cache:** ‏`setup-uv` שומר את התלויות ב-cache כברירת מחדל על runners של GitHub, אז ריצות חוזרות מהירות יותר.

## איפה רואים
- בכל PR, בתחתית: רשימת ה-checks עם ✅ או ❌
- הלשונית **Actions** ב-repo: כל הריצות והלוגים
- ה-badge ב-`README`: מצב ה-CI על `main`
