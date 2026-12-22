# WebCraft AI

WebCraft AI is a full-stack, AI-assisted brand strategy and static website generation platform. It takes a business name, niche, and description, researches the market, produces a brand guideline, waits for user approval, and then generates a responsive 2-3 page HTML website.

The application combines a FastAPI backend, Celery and Redis workflow queue, PostgreSQL and LangGraph checkpoints, LangChain agents, and a Next.js frontend.

## Features

- Account signup, login, logout, access-token refresh, and protected workflow tasks
- Niche and industry characteristic analysis
- Audience, competitor, and SEO analysis
- Brand guideline generation with selectable approval questions
- Explicit approval gate before website generation
- Brand guideline revisions from free-text and structured feedback
- Website wireframe generation
- Parallel planning and design for the execution phase
- Page copy, shared header/footer, and multi-page HTML generation
- Shared-layout and per-page QA passes with limited repair cycles
- Celery job retries and a Redis-backed dead-letter record
- Live workflow polling, event history, chat history, and task ownership checks
- Persistent LangGraph state in PostgreSQL
- Responsive static output with inline CSS and no JavaScript

## How the workflow works

1. A user creates an account and submits a business name, niche/type, and detailed description.
2. The manager agent starts the analysis subgraph:
   niche analysis, audience analysis, competitor analysis, SEO analysis, and brand guideline creation.
3. The frontend presents the brand guideline and structured approval questions.
4. The user approves the guideline or requests changes.
5. Approval unlocks the execution subgraph:
   wireframe, design system, content, shared navigation/footer, page generation, and QA.
6. WebCraft AI creates 2-3 static pages and saves the generated HTML in the task snapshot.
7. Follow-up messages continue in the same LangGraph thread and can update or regenerate parts of the project.

Generated pages use self-contained HTML and inline CSS. Optional placeholder photographs come from deterministic Picsum URLs, so an internet connection is needed to display those images. No external JavaScript or stylesheets are loaded.

## Technology stack

### Backend

- Python 3.11+
- FastAPI
- SQLAlchemy async with PostgreSQL
- Pydantic
- LangChain and LangGraph
- Celery
- Redis
- JWT authentication and Argon2 password hashing

### Frontend

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS 4
- Next.js server-side backend integration

## Project structure

```text
agent/                 LangChain agents, tools, models, state, and generation pipeline
api/                   FastAPI auth and workflow routers
database/              SQLAlchemy models and PostgreSQL session setup
graph/                 LangGraph analysis and execution subgraphs
services/              Celery application and worker task implementation
tools/                 Additional research/tool helpers
frontend/              Next.js application
tests/                 Generation pipeline unit and routing tests
main.py                FastAPI application entry point
settings.py            Environment-backed application and model settings
docker-compose.yml     PostgreSQL and Redis development services
requirements.txt      Python dependencies
```

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- npm
- Docker and Docker Compose, or local PostgreSQL 17 and Redis 7 installations
- API access for at least one compatible OpenAI-format or supported LangChain model provider

## Quick start

### 1. Clone the repository

```bash
git clone https://github.com/shohag-shadow/WebCraft-Ai.git
cd WebCraft-Ai
```

### 2. Create the Python environment

```bash
python -m venv .venv
source .venv/bin/activate

# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Start PostgreSQL and Redis

Docker Compose is the simplest setup:

```bash
docker compose up -d
docker compose ps
```

This starts:

| Service | Default address | Container |
| --- | --- | --- |
| PostgreSQL | `localhost:5432` | `webcraft-db` |
| Redis | `localhost:6379` | `webcraft-queue` |

PostgreSQL credentials for this Compose setup are `app` / `app`, and the database name is `webcraft`. Redis has no password locally.

### 4. Configure the backend

Create a `.env` file in the repository root:

```dotenv
# PostgreSQL
DATABASE_URL=postgresql+psycopg://app:app@localhost:5432/webcraft

# Authentication
ALGORITHM=HS256
SECRET_KEY=replace-with-a-long-random-secret
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=30

# Primary model
MODEL_NAME=your-primary-model
MODEL_PROVIDER=openai
BASE_URL=https://your-openai-compatible-provider.example/v1
API_KEY=your-primary-api-key
TEMPERATURE=0.0
REASONING_EFFORT=medium
MAX_RETRIES=1

# First fallback model
FALLBACK_1_MODEL_NAME=your-fallback-model
FALLBACK_1_MODEL_PROVIDER=openai
FALLBACK_1_BASE_URL=https://your-openai-compatible-provider.example/v1
FALLBACK_1_API_KEY=your-fallback-api-key
FALLBACK_1_TEMPERATURE=0.0
FALLBACK_1_REASONING_EFFORT=low
FALLBACK_1_MAX_RETRIES=1

# Second fallback model
FALLBACK_2_MODEL_NAME=your-second-fallback-model
FALLBACK_2_MODEL_PROVIDER=openai
FALLBACK_2_BASE_URL=https://your-openai-compatible-provider.example/v1
FALLBACK_2_API_KEY=your-second-fallback-api-key
FALLBACK_2_TEMPERATURE=0.0
FALLBACK_2_REASONING_EFFORT=low
FALLBACK_2_MAX_RETRIES=1

# Better model used for wireframes, code generation, and QA
BETTER_MODEL_NAME=your-capable-model
BETTER_MODEL_PROVIDER=openai
BETTER_MODEL_BASE_URL=https://your-openai-compatible-provider.example/v1
BETTER_MODEL_API_KEY=your-better-model-api-key
BETTER_MODEL_TEMPERATURE=0.0
BETTER_MODEL_REASONING_EFFORT=medium
BETTER_MODEL_MAX_RETRIES=1

# Celery and workflow storage
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
WORKFLOW_REDIS_URL=redis://localhost:6379/1
CELERY_MAX_RETRIES=3
CELERY_DEAD_LETTER_QUEUE=workflow_dlq

# Agent and model timeouts
AGENT_TIMEOUT_SECONDS=600
MODEL_TIMEOUT_SECONDS=90

# Optional: comma-separated keys for round-robin model requests
# API_KEYS_LIST=key-1,key-2,key-3
```

Replace every placeholder and use provider-specific model names and API endpoints. Never commit real API keys or the final `SECRET_KEY`.

Environment variable reference:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Async SQLAlchemy PostgreSQL connection string |
| `ALGORITHM` | JWT signing algorithm |
| `SECRET_KEY` | JWT signing and verification secret |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-token lifetime |
| `MODEL_*` | Primary manager model configuration |
| `FALLBACK_1_*` / `FALLBACK_2_*` | Manager fallback model configuration |
| `BETTER_MODEL_*` | Model used by the wireframe, design/code, and QA stages |
| `BASE_URL` and fallback/better base URLs | OpenAI-compatible provider endpoint |
| `API_KEYS_LIST` | Optional API-key rotation list |
| `CELERY_BROKER_URL` | Redis queue broker |
| `CELERY_RESULT_BACKEND` | Redis Celery result backend |
| `WORKFLOW_REDIS_URL` | Redis-backed workflow events and snapshots |
| `CELERY_MAX_RETRIES` | Maximum Celery task retries |
| `AGENT_TIMEOUT_SECONDS` | Long-running workflow timeout |
| `MODEL_TIMEOUT_SECONDS` | Per-model request timeout |

Keep `REFRESH_TOKEN_EXPIRE_DAYS` and the frontend `REFRESH_TOKEN_MAX_AGE` in sync. For example, 30 days is `2592000` seconds.

### 5. Start the Celery worker

From the repository root, with the virtual environment activated:

```bash
PYTHONPATH=. celery -A services.celery:celery_app worker --loglevel=info --pool=solo
```

Use `--pool=solo` for local development, especially on Windows or environments where Celery prefork process behavior is inconvenient.

### 6. Start the FastAPI server

Open another terminal:

```bash
source .venv/bin/activate
uvicorn main:app --reload
```

FastAPI is available at:

- API root: `http://localhost:8000`
- Interactive Swagger documentation: `http://localhost:8000/docs`
- OpenAPI schema: `http://localhost:8000/openapi.json`

The API creates database tables and initializes the LangGraph Postgres checkpointer when the worker first processes a workflow.

### 7. Configure and start the frontend

Create `frontend/.env.local`:

```dotenv
API_URL=http://localhost:8000
ACCESS_TOKEN_MAX_AGE=1800
REFRESH_TOKEN_MAX_AGE=2592000
```

Then install dependencies and run Next.js:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Running the tests

The included suite exercises image URL stability, page slug uniqueness, wireframe limits, page repair routing, and execution-graph behavior.

From the repository root:

```bash
python -m unittest tests.test_generation_pipeline
```

You can also run:

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## Main API endpoints

All workflow endpoints require a valid access token.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/auth/signup` | Create a user |
| `POST` | `/auth/login` | Exchange email/password for tokens |
| `POST` | `/auth/refresh` | Refresh the access token |
| `GET` | `/auth/me` | Read the authenticated user |
| `POST` | `/workflow/tasks` | Create a brand and website workflow |
| `GET` | `/workflow/tasks` | List tasks owned by the current user |
| `GET` | `/workflow/tasks/{task_id}` | Poll status, events, snapshots, and chat history |
| `POST` | `/workflow/tasks/{task_id}/messages` | Send follow-up feedback |
| `POST` | `/workflow/tasks/{task_id}/brand-guideline` | Approve or revise the brand guideline |

The FastAPI login route accepts form fields (`username` and `password`). `username` is the user's email address.

## Data and delivery behavior

- PostgreSQL stores application users and LangGraph checkpoint state.
- Redis stores workflow ownership, task metadata, chat messages, event history, snapshots, and Celery results.
- Task snapshots and events expire after 7 days.
- Workflow tasks are owned by the creating user and cannot be polled or continued by another account.
- A follow-up or approval cannot be dispatched while the previous Celery job is still running.
- Generated HTML is stored as task state and is delivered through the task snapshot rather than being included in agent chat responses.
- The project can generate at most 3 pages and requires at least 2 pages for the website execution graph.

## Troubleshooting

### PostgreSQL connection failures

Check the container and database URL:

```bash
docker compose ps
docker compose logs shop-db
```

The default Compose URL is:

```text
postgresql+psycopg://app:app@localhost:5432/webcraft
```

### Redis connection failures

Verify Redis:

```bash
docker compose logs redis
redis-cli ping
```

Expected response: `PONG`.

### The frontend cannot reach the API

Confirm all of these are running:

1. FastAPI on port `8000`
2. Celery worker
3. Next.js on port `3000`
4. `frontend/.env.local` contains the correct `API_URL`

### Model authentication or timeout errors

- Confirm `API_KEY` and provider/model names.
- If using an OpenAI-compatible provider, set `BASE_URL` and `BETTER_MODEL_BASE_URL`.
- Increase `MODEL_TIMEOUT_SECONDS` only if the provider can support it.
- Add fallback models and make sure their credentials are valid.
- If `API_KEYS_LIST` is set, it overrides the configured key with round-robin requests for the known model configurations.

### Celery tasks retry indefinitely

Check worker logs for provider errors, then inspect Redis and workflow dead-letter events. The worker retries tasks up to `CELERY_MAX_RETRIES`, stores permanent failures under `workflow:dlq:{task_id}`, and sends a dead-letter Celery task.

## Security notes

- Do not commit `.env`, `.env.local`, API keys, database passwords, or JWT secrets.
- Replace the default/placeholder JWT secret with a long random value.
- Rotate any credentials that have already been committed to Git history.
- Use HTTPS and managed secrets for deployed environments.
- Redis and PostgreSQL ports should not be publicly exposed in production.
- Tasks and API routes have user ownership/authorization checks, but production deployments should add rate limiting and reverse-proxy protections.

## License

No license file is currently included in this repository. Add a license before redistributing or publishing the project as open source.
