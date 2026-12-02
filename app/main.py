"""FastAPI entry point for Generative AI Studio."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import init_db
from app.routes import dashboard, history, image, system, text
from app.services.ai_providers import AIProviderError


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite tables and storage directories on application startup."""
    settings.generated_images_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Full-stack Generative AI web application demonstrating real AI text generation, "
        "real AI image generation, persistent SQLite history, and live analytics."
    ),
    lifespan=lifespan,
)

# Allow local frontend development or reverse-proxied origins cleanly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AIProviderError)
async def ai_provider_exception_handler(_request: Request, exc: AIProviderError) -> JSONResponse:
    """Return structured, user-friendly JSON errors for AI provider failures."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.message,
            "error_code": exc.error_code,
        },
    )


# Ensure storage dir and SQLite schema exist even in serverless environments
settings.generated_images_dir.mkdir(parents=True, exist_ok=True)
init_db()

# Register API routers
app.include_router(system.router)
app.include_router(text.router)
app.include_router(image.router)
app.include_router(history.router)
app.include_router(dashboard.router)

# Serve frontend static assets cleanly
frontend_dir = settings.frontend_dir
if (frontend_dir / "css").is_dir():
    app.mount("/css", StaticFiles(directory=frontend_dir / "css"), name="css")
if (frontend_dir / "js").is_dir():
    app.mount("/js", StaticFiles(directory=frontend_dir / "js"), name="js")
if (frontend_dir / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the Generative AI Studio single-page web workspace."""
    return FileResponse(frontend_dir / "index.html")
