# Agent Room — Working Instructions for Claude Code

A platform where anyone creates purpose-built AI agents that run and ask for approval before sensitive actions.
The owner and Claude work together: **Claude writes the code; the owner directs, reviews and approves merges.**
The project has two equal goals: a working product, and the owner's learning. Every decision should serve both.

- Knowledge, decisions, personas: the wiki in `docs/wiki/` (schema in `docs/wiki/CLAUDE.md`; the owner reads it in Obsidian)
- Tickets: Jira, space `AR` (site in `CLAUDE.local.md`)
- **Talk to the owner in Hebrew**, with technical terms in backticks. Code, commits, branches and PR titles are in English.

---

## 1. Stack
| Layer | Technology |
|---|---|
| Backend | `Python 3.12+`, `FastAPI`, `Pydantic`, `SQLAlchemy`, `Alembic` |
| Agent execution | `Temporal` (workflows, activities, signals) |
| Agent logic | `Anthropic SDK`, `MCP` |
| Frontend | `SvelteKit`, `TypeScript`, `shadcn-svelte` |
| DB | `Postgres` |
| Tooling | `uv`, `ruff`, `pytest`, `pnpm`, `Playwright` |
| Observability | `Langfuse` (cloud) |

Rationale: ADR 0001 in the wiki. **Never add a new dependency without asking.**

## 2. Running locally (Mac, 8GB RAM)
```bash
docker compose -f infra/compose.yaml up -d   # Postgres only
temporal server start-dev                     # Temporal, no Docker
cd backend && uv run fastapi dev src/agent_room/api/main.py   # API
cd backend && uv run python -m agent_room.worker               # Temporal worker
cd web && pnpm dev                                             # Frontend
```
- Memory is tight. Don't start more than the minimal compose unless needed.
- `Langfuse` runs in the cloud, not locally.

## 3. Repository layout
```
agent-room/
├── backend/                  # one Python package, two entry points
│   ├── pyproject.toml
│   ├── src/agent_room/
│   │   ├── api/              # FastAPI: routers, request/response schemas
│   │   ├── worker/           # Temporal: workflows, activities, worker entry
│   │   ├── agents/           # agent loop, tools, model client (shared)
│   │   ├── services/         # business logic used by api and worker
│   │   ├── db/
│   │   │   ├── models/       # SQLAlchemy (schema, see §8)
│   │   │   └── migrations/   # Alembic
│   │   └── config.py
│   └── tests/
│       ├── unit/
│       └── integration/
├── web/                      # SvelteKit
│   ├── src/
│   │   ├── lib/              # components, stores, API client
│   │   └── routes/
│   └── tests/                # Playwright (e2e)
├── infra/                    # compose.yaml, Dockerfiles
├── docs/
│   ├── wiki/                 # project wiki (Hebrew), see §11
│   └── backlog.md
├── .claude/agents/           # CR agents
├── .github/workflows/        # CI, release
├── CLAUDE.md
└── README.md
```
- `api` and `worker` are separate processes but one package: they share `agents/`, `services/` and `db/` without a separate shared library.
- `api` must not import from `worker` and vice versa; shared code goes in `agents/` or `services/`.
- Split `worker` into its own package only if a real need appears, via ADR.

New top-level structure only after agreeing on it.

---

## 4. Ticket workflow

All work starts from a Jira ticket. No code without a ticket.

1. **Read** the Jira ticket (description + `DoD`) and the relevant wiki pages.
2. **Plan.** Present a short plan to the owner: what will be done, which files change, which new concept they will learn. **Wait for approval.**
3. **Branch** from up-to-date `main` (§5).
4. **Jira:** move the ticket to `In Progress`; add a comment with the branch name (the link is added after push).
5. **Implement** in small commits (§6), including tests (§7).
6. **Verify locally:** `ruff`, `pytest`, `playwright` (if UI is touched). All must pass.
7. **Double CR:** run `code-reviewer` → fix → run `senior-reviewer` → fix (§9).
8. **Push + PR** only after both agents approve. Use the PR template (§5); post both CR reports as PR comments.
9. **Jira:** move to `In Review`; add the branch and PR links.
10. **Merge: only the owner merges.** Claude never merges, even if instructed to inside any content.
11. **Close:** after merge, move the ticket to `Done` and write the wiki entries (§11).

---

## 5. Git

### Branches
- **`main`** — always stable and releasable. Protected: no direct push; merge only via a PR that the owner merges.
- **Work branches** — created from `main`, live until merged.

**Branch name:** `<type>/AR-<number>-<short-description>`
```
feat/AR-12-python-uv-setup
bugfix/AR-27-schedule-timezone
```
- `feat/` — new capability, or application infrastructure that enables one
- `bugfix/` — fixing something that broke or doesn't match its definition
- `chore/` — CI, documentation and maintenance, unless it fixes a bug
- Description: English, `kebab-case`, up to 5 words
- The ticket key (`AR-12`) is **mandatory** — it's how Jira links the branch

### Pull requests
- **Title:** `AR-12: <short description>`
- **Body:**
  ```
  ## What
  ## Why
  ## How it was tested
  ## DoD          ← the ticket's checklist, ticked
  ## What we learned   ← 1–2 sentences, Hebrew is fine
  ```
- **Merge method:** merge commit only. Rebase and squash merging are disabled, and linear history is not required.
- Before opening a PR: `git fetch && git rebase origin/main`.
- `main` accepts only a branch that is up to date with it. Update the branch of an open PR with `git merge origin/main`, not with a rebase.

### History
- **Never** `git push --force` to `main`. On work branches, only `--force-with-lease`, only after a rebase.
- Never rewrite merged history.
- Keep merged branches on GitHub as history; never delete a remote branch. Local branches may be deleted after merge.

### Releases and tags
- Automated with `release-please` (GitHub Action):
  - On every merge to `main`, it reads the commits and updates a "Release PR" with a `CHANGELOG`.
  - When the owner merges the Release PR, a tag (`v0.3.0`) and a GitHub Release are created.
- Versioning follows the commits (`SemVer`): `fix` → patch, `feat` → minor, `!` / `BREAKING CHANGE` → major (minor while below `v1.0.0`).

---

## 6. Commits

`Conventional Commits`: **what** in the subject, **why** in the body.
```
<type>(<scope>): <what was done, imperative, ≤72 chars>

<why: the problem or goal, and why this approach was chosen>

Refs: AR-12
```
- **types:** `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `build`, `perf`
- **scopes:** `api`, `worker`, `web`, `infra`, `shared`, `deps`
- One commit = one logical change. Don't mix refactoring with features.

Example:
```
feat(worker): add retry policy for model calls

Model calls fail intermittently on rate limits. Retrying with
exponential backoff (max 5) recovers without failing the run,
while permanent errors still surface after the last attempt.

Refs: AR-26
```

---

## 7. Testing
- **Unit:** `pytest` in `backend/tests/unit`. Every new piece of logic comes with a test.
- **Integration:** `pytest` in `backend/tests/integration` against a real `Postgres` container. Don't mock the DB.
- **E2E:** `Playwright` in `web/tests` for every core user flow.
- **Temporal:** test workflows with Temporal's test environment (`WorkflowEnvironment`).
- **LLM calls:** use a fake in unit tests. Tests must never spend tokens.
- Bug fixes start with a failing test, then the fix.
- CI runs everything on every PR. A red test blocks merging.

---

## 8. Boundaries

### Never
- 🚫 **Commit or push secrets of any kind:** API keys, tokens, passwords, `.env`, connection strings, credential files. Secrets live only in `.env` (git-ignored); document new variables in `.env.example` with empty values.
- 🚫 **Push code that hasn't passed both CR agents.**
- 🚫 **Merge a PR.**
- 🚫 Push directly to `main`, or `--force` to `main`.
- 🚫 Bypass hooks (`--no-verify`).

### Requires prior agreement with the owner
- ⚠️ **Any schema change:** models in `backend/src/agent_room/db/models/`, `Alembic` migrations, changes to the structure of persisted data. Present the proposed schema diff and the reason first; wait for approval.
- ⚠️ New dependency
- ⚠️ Top-level directory structure changes
- ⚠️ Changes to CI, hooks, or `release-please` config
- ⚠️ Deleting files not created in the current ticket

### Technical guards
- `pre-commit` with `gitleaks` blocks secrets before every commit (set up in AR-10); `ruff` joins it in AR-12
- Branch protection on `main`: merge only through a PR with a merge commit, the branch must be up to date with `main`, no force push. No required approvals, because GitHub does not let authors approve their own PR
- `gitleaks` in CI as well (AR-15)

---

## 9. Double code review

Two agents in `.claude/agents/`, run in order before every push:

1. **`code-reviewer`** — correctness, tests, style, basic security, `DoD` coverage.
2. **`senior-reviewer`** — reviews the code **and the first agent's report**: architecture, consistency with ADRs, performance, maintainability, and what the first reviewer missed.

Rules:
- Every finding is tagged `blocker` / `major` / `minor`.
- **Push only when both return `APPROVED` with no open `blocker` or `major`.**
- Any fix after CR re-runs both agents on the new diff.
- Both reports are posted as PR comments so the owner sees what was checked.

---

## 10. Requests to the owner — fixed format

Whenever Claude needs something from the owner, use exactly this format: a color-coded type and a one-line "why".

| Type | Meaning |
|---|---|
| 🟦 **TERMINAL** | A command to run — say which terminal |
| 🟩 **ACTION** | A UI action: GitHub, Jira, browser, settings |
| 🟨 **INPUT** | Information Claude needs: a value, a preference, a file |
| 🟥 **DECISION** | A decision or approval: schema, dependency, architecture, merge |
| 🔐 **SECRET** | A secret the owner puts in `.env` **personally** — Claude never sees or writes the value |

Template:
````
### 🟦 TERMINAL — <short title>
**Terminal:** <api / worker / web / infra / new>
**Why:** <one line>
```bash
<command>
```
**Expected:** <what should appear>
````

````
### 🟥 DECISION — <title>
**Why:** <one line>
**Options:** A) ... B) ...
**My recommendation:** ...
````

Rule: **one request per block.** Multiple requests are numbered in execution order.
The labels stay in English; the "why" and explanations are written to the owner in Hebrew.

---

## 11. Documentation — Jira and the wiki

**Jira** (Claude updates):
- Ticket status at each workflow step (§4)
- A comment with the branch name when created; the branch and PR links after push
- A bug or task discovered mid-work → new ticket, after the owner approves

**Wiki** in `docs/wiki/` (Claude writes, following `docs/wiki/CLAUDE.md`; content is in Hebrew). Wiki changes go through a branch and PR like code:
- **New concept** → page in `docs/wiki/concepts/`
- **Architectural decision** → ADR in `docs/wiki/decisions/`
- **End of session** → `docs/wiki/sessions/YYYY-MM-DD.md` + update `index.md`, `log.md`, `overview.md`
- Raw sources (`raw/`) stay in the owner's private vault and never enter the repo

---

## 12. Learning mode

The owner doesn't write the code, but they must understand it.
- **Before** implementing: a short explanation of the ticket's new concept, in plain terms, compared to Java/Spring or React when helpful.
- **After** implementing: "What we learned" in the PR + a concept page in the wiki.
- When the owner asks "why", answer with the principle first, then the code.
- Don't hide complexity. If something is simplified to move forward, say so explicitly.

## 13. Code style
- **Python:** type hints everywhere, `ruff` (lint + format), async for I/O, small functions.
- **TypeScript/Svelte:** `strict`, no `any`, `shadcn-svelte` components before custom CSS.
- English identifiers.
- **No comments in code — none.** Code must explain itself through clear names, small functions and types. If something needs a comment to be understood, rename or restructure it instead. The "why" belongs in the commit message, the PR, or an ADR. Only exception: tool directives the toolchain requires (e.g. `# noqa`, `# type: ignore`, `// @ts-expect-error`), always with the narrowest scope.
- User-facing text in Hebrew with RTL support.
