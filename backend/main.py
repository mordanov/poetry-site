import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import os
import uvicorn
from dotenv import load_dotenv

# Load environment variables from .env file in project root
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

from database import init_db
from routers import poems, about, comments, auth, ai as ai_router
from ai import jobs as ai_jobs

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with ai_jobs.session_factory() as db:
        await ai_jobs.fail_interrupted(db)
    yield

app = FastAPI(title="Poetry Site API", lifespan=lifespan)

# Increase max upload size to 100MB for ZIP exports/imports
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=3600,
)

uploads_dir = os.getenv("UPLOADS_DIR", "/app/data/uploads/poems")
app.mount("/uploads", StaticFiles(directory=os.path.dirname(uploads_dir)), name="uploads")

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(poems.router, prefix="/api/poems", tags=["poems"])
app.include_router(about.router, prefix="/api/about", tags=["about"])
app.include_router(comments.router, prefix="/api/comments", tags=["comments"])
app.include_router(ai_router.router, prefix="/api/ai", tags=["ai"])

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/config")
def get_config():
    """Return public configuration values"""
    return {
        "poet_name": os.getenv("POET_NAME", "Famous poet")
    }

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        limit_max_requests=10000,
        limit_concurrency=100,
        # Increase limits for file uploads (100MB max body size)
        log_level="info"
    )
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
