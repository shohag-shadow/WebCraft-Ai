FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app

COPY agent ./agent
COPY api ./api
COPY database ./database
COPY graph ./graph
COPY services ./services
COPY tools ./tools
COPY deploy/run_render.py ./deploy/run_render.py
COPY logging_config.py main.py settings.py ./

USER app
EXPOSE 10000

CMD ["python", "deploy/run_render.py"]
