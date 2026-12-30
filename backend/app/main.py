from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.config import settings
from app.limiter import limiter
from app.routes.chat import router as chat_router
from app.routes.documents import router as documents_router
from app.routes.health import router as health_router
from app.services.llm_service import llm_service

STATIC_DIR = (Path(__file__).resolve().parent.parent / "static").resolve()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await llm_service.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(chat_router)

    # Single-container deployment: serve built React SPA if static/ exists
    if STATIC_DIR.is_dir():
        assets_dir = STATIC_DIR / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        index_file = STATIC_DIR / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith(("documents/", "chat/")):
                raise HTTPException(status_code=404, detail="Not found")
            if full_path:
                candidate = (STATIC_DIR / full_path).resolve()
                if candidate.is_relative_to(STATIC_DIR) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(index_file)
    else:

        @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
        async def root():
            return {"service": settings.app_name, "status": "ok", "health": "/health"}

    return app


app = create_app()
