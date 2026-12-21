# Brand Strategy & Website Wireframe Generator

## Generated websites

Generated sites contain 2-3 responsive static HTML pages with inline CSS, accessible
navigation, and modern hover/focus styling. When photography is useful, the page
generator uses deterministic Picsum placeholder image URLs; viewing those images
requires an internet connection. No external scripts, stylesheets, or fonts are loaded.

## Prerequisites
- Python 3.11+
- PostgreSQL (running on `localhost:5432`)
- Redis (running on `localhost:6379`)

## 1. Environment Setup

Create and activate a virtual environment, then install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```dotenv
# Optional: comma-separated API keys used in round-robin order, one per model request
API_KEYS_LIST=key1,key2,key3

# Database
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/helpflow_db

# Auth
ALGORITHM=HS256
SECRET_KEY=replace-with-a-strong-secret-key
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=30

# Primary Model
MODEL_NAME=gpt-6.2-sol
MODEL_PROVIDER=openai
API_KEY=your-primary-api-key
TEMPERATURE=0.0
REASONING_EFFORT=medium
MAX_RETRIES=1

# Fallback 1 Model
FALLBACK_1_MODEL_NAME=gpt-5.4-mini
FALLBACK_1_MODEL_PROVIDER=openai
FALLBACK_1_API_KEY=your-fallback-1-api-key
FALLBACK_1_TEMPERATURE=0.0
FALLBACK_1_MAX_RETRIES=1

# Fallback 2 Model
FALLBACK_2_MODEL_NAME=claude-sonnet-4-6
FALLBACK_2_MODEL_PROVIDER=anthropic
FALLBACK_2_API_KEY=your-fallback-2-api-key
FALLBACK_2_TEMPERATURE=0.0
FALLBACK_2_MAX_RETRIES=1

# Better Model (website wireframe, website code, QA review)
BETTER_MODEL_NAME=your-model-name
BETTER_MODEL_PROVIDER=openai
BETTER_MODEL_BASE_URL=your-model-base-url
BETTER_MODEL_API_KEY=your-better-model-api-key
BETTER_MODEL_TEMPERATURE=0.0
BETTER_MODEL_REASONING_EFFORT=medium
BETTER_MODEL_MAX_RETRIES=1
```

## 2. Start Required Services

Ensure **PostgreSQL** and **Redis** are running:

```bash
# Example using Docker
docker compose up -d

```

## 3. Run the Application

Open two terminals with your virtual environment activated:

**Terminal 1 — Start the Celery Worker:**
```bash
PYTHONPATH=. celery -A services.celery:celery_app worker --loglevel=info --pool=solo

```

**Terminal 2 — Start the FastAPI Server:**
```bash
uvicorn main:app --reload
```

The API and interactive docs will be available at `http://localhost:8000/docs`.
