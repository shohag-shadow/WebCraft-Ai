import logging
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from settings import database_settings

logger = logging.getLogger(__name__)

engine = create_async_engine(database_settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
logger.info("Database engine created")



class Base(DeclarativeBase):
    pass


async def init_db() -> None:
    logger.info("Creating database tables if missing")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception:
        logger.exception("Database table initialization failed")
        raise
    logger.info("Database tables ready")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session