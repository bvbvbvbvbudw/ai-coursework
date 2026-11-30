"""FastAPI application entry point with lifespan DB initialization and static SPA hosting."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import settings
from app.db.repository import AuditRepository
from app.services.audit_manager import AuditManager

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    repo = AuditRepository(settings.db_path)
    await repo.init_db()
    app.state.repository = repo
    app.state.audit_manager = AuditManager(repo)
    yield


app = FastAPI(
    title="Агент для SEO та маркетингового аналізу веб-ресурсів",
    description="Мультиагентна система аудиту SEO, GEO, Loading, Адаптивності, Контенту та Пошукової присутності",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(api_router)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_spa() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
