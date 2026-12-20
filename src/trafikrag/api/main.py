"""main.py: FastAPI ana uygulama çatısı."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from trafikrag.env import load_env_file

load_env_file()  # DATABASE_URL, APP_CONFIG; router'lar içe aktarılmadan önce

from trafikrag.api.routers import analyze, decisions  # noqa: E402

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

app = FastAPI(
    title="Trafik Kazası Tazminat RAG & Analiz API",
    version="1.0.0",
    description="Emsal karar analizi ve deterministik tazminat hesaplama sistemi API'si.",
)

# Yerel geliştirme erişimi için CORS ayarı
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Router'ları ekle
app.include_router(analyze.router, prefix="/api")
app.include_router(decisions.router, prefix="/api")


@app.get("/api/health", tags=["System"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "trafikrag-api"}


# Sade HTML/CSS/JS + Bootstrap ön yüzünü kök dizinden sun
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
