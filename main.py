from contextlib import asynccontextmanager
from fastapi import FastAPI
from database.session import engine, init_db
import database.schemas
from api.routers.auth import auth_router
from api.routers.brand_workflow import workflow_router
@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    await engine.dispose()

app = FastAPI(lifespan=lifespan)

app.include_router(auth_router)
app.include_router(workflow_router)