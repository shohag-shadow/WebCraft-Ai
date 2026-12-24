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
- Targeted website editing by stable wireframe section ID, with clarification when the target is ambiguous
- Preview element picking, page-scoped edits, focused QA, and undo for the latest saved change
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
7. Follow-up messages continue in the same LangGraph thread. The website editor can inspect elements and their parent elements, then make focused changes using the wireframe and design system. Users can pick an identified element in the preview and attach it to a chat request, or use the pick button when the editor needs clarification. Page slugs disambiguate elements across pages. Focused edits apply only to the selected page; editing a header or footer copy does not automatically update copies on other pages. Focused QA reviews changed elements and local layout context, with one repair attempt before saving. A failed edit leaves the saved website unchanged and does not run the full site-generation QA workflow.
8. The user can undo the most recent saved website edit or full regeneration.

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
graph/                 LangGraph analysis, execution, and website-editing subgraphs
services/              Celery application and worker task implementation
tools/                 Additional research/tool helpers
frontend/              Next.js application
tests/                 Backend unit and workflow regression tests
main.py                FastAPI application entry point
settings.py            Environment-backed application and model settings
docker-compose.yml     PostgreSQL and Redis development services
requirements.txt      Python dependencies
```

## Prerequisites

- Python 3.11 or newer
- Node.js 20.9 or newer (required by Next.js 16)
- npm
- Docker and Docker Compose, or local PostgreSQL 17 and Redis 7 installations
- API access and quota for the configured chat models. The supplied dependencies support
  OpenAI-compatible providers; other LangChain providers may require an extra package.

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

If you do not already have a root `.env`, copy the template:

```bash
cp .env.example .env
```

Edit `.env` and replace the example model names, provider IDs, API keys, and optional
base URLs with values for your model provider. Configure a primary model, fallback
models, and `BETTER_MODEL_*` (used for wireframes, website generation, and QA).
The configured models must be available to your account and have sufficient request
quota. The sample values are placeholders, not working credentials.

The local Compose database defaults match the template:
`postgresql+psycopg://app:app@localhost:5432/webcraft`. Set a long, random `SECRET_KEY`
before exposing the app outside local development. `.env` is ignored by Git; do not
commit credentials.

Environment variable reference:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Async SQLAlchemy PostgreSQL connection string |
| `ALGORITHM` | JWT signing algorithm |
| `SECRET_KEY` | JWT signing and verification secret |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-token lifetime |
| `MODEL_*` | Primary manager model and provider configuration |
| `FALLBACK_1_*` / `FALLBACK_2_*` | Fallback model and provider configuration |
| `BETTER_MODEL_*` | Model used by wireframe, website generation, editing, and QA stages |
| `BASE_URL` and fallback/better base URLs | Optional provider endpoint override |
| `API_KEYS_LIST` | Optional API-key rotation list |
| `CELERY_BROKER_URL` | Redis queue broker |
| `CELERY_RESULT_BACKEND` | Redis Celery result backend |
| `WORKFLOW_REDIS_URL` | Redis-backed workflow events and snapshots |
| `CELERY_MAX_RETRIES` | Maximum Celery task retries |
| `CELERY_DEAD_LETTER_QUEUE` | Queue name used for exhausted tasks |
| `AGENT_TIMEOUT_SECONDS` | Fallback timeout for agent calls without a per-agent budget |
| `WORKFLOW_TIMEOUT_SECONDS` | Maximum active time for one manager workflow attempt |
| `MODEL_TIMEOUT_SECONDS` | Fallback model request timeout; agents use their timeout from `agent/limits.py` |

Keep `REFRESH_TOKEN_EXPIRE_DAYS` and the frontend `REFRESH_TOKEN_MAX_AGE` in sync. For example, 30 days is `2592000` seconds.

Optional logging settings are `LOG_LEVEL`, `LOG_JSON`, and `SQL_ECHO`. Model-specific
timeouts can be set with `FALLBACK_1_TIMEOUT_SECONDS`, `FALLBACK_2_TIMEOUT_SECONDS`,
and `BETTER_MODEL_TIMEOUT_SECONDS`.
API and Celery worker logs use the shared stdout formatter and tracing context.

Per-agent output-token caps and agent-call timeouts are defined in `agent/limits.py`.
The manager has a 12,000-token output cap, a 300-second limit for each model request, and
a separate 30-minute workflow-attempt deadline. Other agents use their agent-call timeout
for each model request, including fallback and API-key-rotated models.

The shared layout generator, shared layout QA, page generator, and QA reviewer have no
outer agent-call time limit. Each of their model HTTP requests gets a 300-second timeout,
including repair runs, fallback models, and rotated API keys. Model SDK retries are set
to 0, so each request uses one timeout only. Celery retries start another bounded attempt.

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

FastAPI's local API base URL and documentation are:

- API base URL: `http://localhost:8000`
- Interactive Swagger documentation: `http://localhost:8000/docs`
- OpenAPI schema: `http://localhost:8000/openapi.json`

API startup creates the application tables. The Celery worker initializes the
LangGraph PostgreSQL checkpointer when it first processes a workflow.

### 7. Configure and start the frontend

Create `frontend/.env.local`:

```dotenv
API_URL=http://localhost:8000
ACCESS_TOKEN_MAX_AGE=1800
REFRESH_TOKEN_MAX_AGE=2592000
```

`API_URL` is the URL the Next.js server uses to call FastAPI. Keep the token cookie
lifetimes aligned with the backend access and refresh token lifetimes above.

Then install dependencies and run Next.js:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000`.

## Running the tests

From the repository root:

```bash
.venv/bin/python -m unittest discover -s tests
```

The Python suite covers workflow routing, editing and undo, polling, page generation,
and related helpers. Frontend checks:

```bash
npm --prefix frontend run lint
npm --prefix frontend run build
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
| `POST` | `/workflow/tasks/{task_id}/retry` | Retry a failed or cancelled task |
| `POST` | `/workflow/tasks/{task_id}/cancel` | Cancel a queued or running task |
| `DELETE` | `/workflow/tasks/{task_id}` | Remove a finished or cancelled task and its saved data |
| `POST` | `/workflow/tasks/{task_id}/messages` | Send follow-up feedback |
| `POST` | `/workflow/tasks/{task_id}/brand-guideline` | Approve or revise the brand guideline |

The FastAPI login route accepts form fields (`username` and `password`). `username` is the user's email address.

## Data and delivery behavior

- PostgreSQL stores application users and LangGraph checkpoint state.
- Redis stores workflow ownership, task metadata, replayable job inputs, cancellation markers, chat messages, event history, snapshots, and Celery results.
- Task ownership, metadata, events, snapshots, and chat messages expire after 7 days.
- Workflow tasks are owned by the creating user and cannot be polled or continued by another account.
- A follow-up or approval cannot be dispatched while the previous Celery job is still running.
- Generated HTML is stored as task state and is delivered through the task snapshot rather than being included in agent chat responses.
- The project can generate at most 3 pages and requires at least 2 pages for the website execution graph.
- When one page fails, the workflow keeps the pages that passed and retries only the failed page once. After that retry, a page that still fails is left out of the website, and its error is saved as a QA error.

