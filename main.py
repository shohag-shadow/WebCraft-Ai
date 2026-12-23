import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from logging_config import configure_logging, log_context

configure_logging("api")

from database.session import engine, init_db
import database.schemas
from api.routers.auth import auth_router
from api.routers.brand_workflow import workflow_router

logger = logging.getLogger("api.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("API starting up: initializing database tables")
    try:
        await init_db()
    except Exception:
        logger.exception("API startup failed: database initialization error")
        raise
    logger.info("API startup complete")
    try:
        yield
    finally:
        logger.info("API shutting down: disposing database engine")
        await engine.dispose()
        logger.info("API shutdown complete")


app = FastAPI(lifespan=lifespan)


@app.api_route("/health", methods=["GET", "HEAD"])
async def health_check():
    return {"status": "ok"}


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    started = time.perf_counter()
    with log_context(request_id=request_id):
        logger.info("--> %s %s", request.method, request.url.path)
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "Request failed: %s %s after %dms",
                request.method,
                request.url.path,
                int((time.perf_counter() - started) * 1000),
            )
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "<-- %s %s -> %s (%dms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response


app.include_router(auth_router)
app.include_router(workflow_router)
