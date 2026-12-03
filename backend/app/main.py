# \backend\app\main.py

# backend/app/main.py
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import Base, engine, get_db
from app.core.errors import AppError
from app.services.ollama import OllamaClient, get_ollama

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Path(settings.cv_storage_dir).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)  # swap for Alembic migrations once the schema stabilises
    yield


app = FastAPI(
    title="ApplyPilot AI",
    version="0.1.0",
    description="Local job-application assistant. Human approval required; never auto-submits.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health", tags=["system"])
def health(db: Session = Depends(get_db), llm: OllamaClient = Depends(get_ollama)):
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    ollama = llm.health()
    return {"status": "ok" if db_ok and ollama.get("ok") else "degraded", "database": db_ok, "ollama": ollama}


app.include_router(api_router, prefix="/api/v1")
