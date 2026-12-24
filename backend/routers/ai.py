"""Admin-only AI endpoints. Feature routes live next to their workers and are added per task."""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ai.budget import usage_today
from database import get_db
from models import Admin, AiJob
from routers.auth import get_current_admin

router = APIRouter()


@router.get("/jobs/{job_id}")
async def get_job(job_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    job = await db.get(AiJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {
        "id": job.id, "kind": job.kind, "poem_id": job.poem_id, "status": job.status,
        "result": json.loads(job.result) if job.result else None,
        "error": job.error, "cost_usd": job.cost_usd,
    }


@router.get("/usage")
async def get_usage(admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    return await usage_today(db)
