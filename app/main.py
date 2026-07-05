import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from app.config import settings
from app.database import SessionLocal
from app.errors import install_error_handlers
from app.routers import admin, proxy
from app.services.limits import rebuild_counters_from_logs

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_url = (
        f"redis://:{settings.REDIS_PASSWORD}@"
        f"{settings.REDIS_HOSTNAME}:{settings.REDIS_PORT}/{settings.REDIS_DB}"
        if settings.REDIS_PASSWORD
        else f"redis://{settings.REDIS_HOSTNAME}:{settings.REDIS_PORT}/{settings.REDIS_DB}"
    )
    app.state.redis = Redis.from_url(redis_url, decode_responses=True)

    try:
        async with SessionLocal() as db:
            await rebuild_counters_from_logs(app.state.redis, db)
    except Exception:
        logger.exception("Counter rebuild failed; starting with empty counters.")

    yield

    await app.state.redis.aclose()


def create_app(enable_lifespan: bool = True) -> FastAPI:
    app = FastAPI(lifespan=lifespan if enable_lifespan else None)
    install_error_handlers(app)

    app.include_router(admin.router)
    app.include_router(proxy.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
