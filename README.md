# Agent Room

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
| `.claude/agents/` | Code review agents |

`api` and `worker` are separate processes in one package and do not import each other.

## Setup

```bash
brew install pre-commit gitleaks
pre-commit install
```
