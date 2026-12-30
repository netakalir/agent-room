# Agent Room

[![CI](https://github.com/netakalir/agent-room/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/netakalir/agent-room/actions/workflows/ci.yml)

AI agents that do recurring work on a schedule, read only what you allow, and ask for your approval.

## Layout

| Path | Contents |
|---|---|
| `backend/src/agent_room/api/` | FastAPI routers and schemas |
| `backend/src/agent_room/worker/` | Temporal workflows, activities, worker entry |
| `backend/src/agent_room/agents/` | Agent loop, tools, model client |
| `backend/src/agent_room/services/` | Business logic shared by api and worker |
| `backend/src/agent_room/db/` | SQLAlchemy models and Alembic migrations |
| `backend/tests/` | Unit and integration tests |
| `web/` | SvelteKit app and end-to-end tests |
| `infra/` | Compose file and Dockerfiles |
| `docs/wiki/` | Project wiki (Hebrew): ADRs, concepts, sessions |
| `.github/workflows/` | CI |
| `.claude/agents/` | Code review agents |

`api` and `worker` are separate processes in one package and do not import each other.

## Setup

```bash
brew install uv pre-commit gitleaks
pre-commit install
cd backend && uv sync
```
