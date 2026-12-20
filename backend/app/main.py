from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.admin import router as admin_router
from app.api.analytics import router as analytics_router
from app.api.attachments import router as attachments_router
from app.api.auth import router as auth_router
from app.api.entities import router as entities_router
from app.api.limiter import limiter
from app.api.llm import router as llm_router
from app.api.search import router as search_router
from app.api.settings import router as settings_router
from app.api.signals import router as signals_router
from app.api.theses import router as theses_router
from app.core.config import get_settings


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.worker_queue_enabled:
        from app.worker import worker_app

        async with worker_app.open_async():
            yield
    else:
        yield


def create_app(*, enable_lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title="datamix",
        version="0.4.0",
        lifespan=_lifespan if enable_lifespan else None,
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    @app.get("/api/v1/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(settings_router)
    app.include_router(entities_router)
    app.include_router(search_router)
    app.include_router(signals_router)
    app.include_router(attachments_router)
    app.include_router(theses_router)
    app.include_router(analytics_router)
    app.include_router(llm_router)
    return app


app = create_app()
