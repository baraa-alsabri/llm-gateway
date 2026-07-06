# LLM Gateway
<img width="1572" height="1022" alt="digram" src="https://github.com/user-attachments/assets/5dbfc4d9-8133-4a84-8d12-f5e15531c57e" />

FastAPI gateway for routing user API keys to provider master keys, with admin
management, usage limits, request logs, a terminal CLI, and production Docker
packaging.

## What Is Included

- Admin API protected by `Authorization: Bearer <ADMIN_TOKEN>`.
- Client proxy endpoint protected by generated gateway API keys.
- Encrypted provider master keys using Fernet.
- User, key, provider, limit, log, and usage admin routes.
- Redis-backed usage counters.
- PostgreSQL persistence through SQLAlchemy and Alembic.
- Typer CLI that talks only to admin HTTP endpoints.
- Safe error envelopes and `X-Request-ID` on every response.
- LiteLLM calls wrapped with timeout handling.

## Requirements

- Python 3.14
- PostgreSQL
- Redis
- Docker and Docker Compose for containerized runs

## Environment

Create a `.env` file in the project root:

```env
DATABASE_USERNAME=postgres
DATABASE_PASSWORD=change-me
DATABASE_HOSTNAME=localhost
DATABASE_PORT=5432
DATABASE_NAME=llm_gateway_db

GATEWAY_URL=http://127.0.0.1:8000
ADMIN_TOKEN=change-me
ENCRYPTION_KEY=change-me

REDIS_HOSTNAME=localhost
REDIS_PORT=6379
REDIS_DB=0
# REDIS_PASSWORD=change-me

LLM_TIMEOUT_SECONDS=60
```

Generate a Fernet encryption key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Local Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
alembic upgrade head
uvicorn app.main:app --reload
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
alembic upgrade head
uvicorn app.main:app --reload
```

Health check:

```bash
curl http://127.0.0.1:8000/health
```

## Docker

With a filled `.env`:

```bash
docker compose up --build
```

The API container waits for PostgreSQL and Redis, runs `alembic upgrade head`,
then starts Gunicorn with Uvicorn workers.

## Tests

```bash
pytest
```

The test suite uses fake DB/Redis objects and mocked LiteLLM behavior. It does
not make real provider API calls.

## CLI

The CLI reads `GATEWAY_URL` and `ADMIN_TOKEN` from the environment or `.env`.

```bash
python -m cli.main providers list
python -m cli.main users create --name Acme --label ops
python -m cli.main users list
python -m cli.main users show 1
python -m cli.main keys create 1 --model openai/gpt-4.1 --label prod
python -m cli.main limits set 1 --type token --period daily --cap 100000
python -m cli.main limits show 1
python -m cli.main logs usage
```

`keys create` prints the plaintext gateway key once. Store it immediately.

## Admin API

All admin endpoints require:

```http
Authorization: Bearer <ADMIN_TOKEN>
```

Main groups:

- `POST /admin/providers`
- `GET /admin/providers`
- `DELETE /admin/providers/{provider}`
- `POST /admin/users`
- `GET /admin/users`
- `GET /admin/users/{user_id}`
- `PATCH /admin/users/{user_id}`
- `DELETE /admin/users/{user_id}`
- `POST /admin/users/{user_id}/keys`
- `GET /admin/users/{user_id}/keys`
- `PATCH /admin/keys/{key_id}`
- `DELETE /admin/keys/{key_id}`
- `PUT /admin/users/{user_id}/limits`
- `GET /admin/users/{user_id}/limits`
- `POST /admin/users/{user_id}/limits/reset`
- `GET /admin/logs`
- `GET /admin/users/{user_id}/logs`
- `GET /admin/usage`
- `GET /admin/users/{user_id}/usage`

## Proxy API

Client requests use generated gateway keys:

```http
Authorization: Bearer <gateway_key>
```

Implemented proxy endpoint:

- `POST /v1/chat/completions`

Models must use `provider/model` format, for example:

```json
{
  "model": "openai/gpt-4.1",
  "messages": [
    {"role": "user", "content": "Hello"}
  ]
}
```

## Error Format

Non-success responses return:

```json
{
  "error": {
    "code": "not_found",
    "message": "User not found",
    "type": "request_error"
  }
}
```

Every response includes `X-Request-ID`. Send your own `X-Request-ID` header to
propagate a request ID through the gateway.
