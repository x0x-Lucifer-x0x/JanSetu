"""
JanSetu — Surat Municipal Corporation
AI-Powered Civic Grievance Management Backend
=============================================

Run:
    cd backend
    pip install -r requirements.txt
    cp .env.example .env          # fill in your keys
    uvicorn main:app --reload --port 8000

First-time setup (creates DB tables + seeds admin/officers):
    curl -X POST http://localhost:8000/api/auth/seed-admin

Swagger docs:  http://localhost:8000/docs
ReDoc:         http://localhost:8000/redoc
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import logging, os

from app.config import get_settings
from app.models.database import engine, Base
from app.routes import complaints, auth, analytics

import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

settings = get_settings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.StreamHandler(open('/dev/stdout', 'w', encoding='utf-8') if False else __import__('sys').stdout),
        logging.FileHandler("logs/jansetu.log", encoding="utf-8"),  # add encoding here
    ],
)
logger = logging.getLogger("jansetu")


# ── Startup / Shutdown ────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create all tables on startup
    Base.metadata.create_all(bind=engine)
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    os.makedirs("logs", exist_ok=True)
    logger.info("JanSetu backend started — DB tables ready")
    yield
    logger.info("JanSetu backend shutting down")


# ── App ───────────────────────────────────────────────────────
app = FastAPI(
    title="JanSetu API — Surat Municipal Corporation",
    description="""
AI-powered civic grievance management system for Surat Municipal Corporation.

## Features
- **Complaint submission** with multimodal input (text, image, GPS, voice)
- **AI triage pipeline** — DistilBERT classification + CLIP image verification + LangChain agent (Groq)
- **Automated SLA assignment** and breach detection
- **Department routing** with sub-task decomposition for multi-issue complaints
- **JWT auth** for officers and admins
- **Twilio SMS** notifications

## Quick Start
1. `POST /api/auth/seed-admin` — create default admin + officers
2. `POST /api/auth/login` — login with mobile + password, get JWT token
3. `POST /api/complaints/submit` — submit complaint (public, no auth)
4. `GET /api/complaints/track/{complaint_number}` — track (public)
5. `GET /api/analytics/public` — public stats
    """,
    version="1.0.0",
    lifespan=lifespan,
)

# ── CORS ──────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list + ["*"],  # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static uploads ────────────────────────────────────────────
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

# ── Routers ───────────────────────────────────────────────────
app.include_router(complaints.router)
app.include_router(auth.router)
app.include_router(analytics.router)


# ── Health ────────────────────────────────────────────────────
@app.get("/", tags=["Health"])
def root():
    return {
        "service": "JanSetu API",
        "version": "1.0.0",
        "city": "Surat Municipal Corporation",
        "status": "running",
        "docs": "/docs",
    }

@app.get("/health", tags=["Health"])
def health():
    from datetime import datetime, timezone
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}