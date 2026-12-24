"""Admin-only AI endpoints. Feature routes live next to their workers and are added per task."""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai import fix, image, jobs
from ai.budget import usage_today
from database import get_db
from models import Admin, AiJob, Poem
from routers.auth import get_current_admin
from routers.poems import _poem_to_dict, snapshot_poem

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


@router.post("/poems/{poem_id}/image", status_code=202)
async def create_image(poem_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    if not await db.get(Poem, poem_id):
        raise HTTPException(404, "Poem not found")
    job = await jobs.submit(db, "image", poem_id, image.estimate(), image.make_worker(poem_id))
    return {"job_id": job.id}


@router.post("/poems/{poem_id}/fix", status_code=202)
async def create_fix(poem_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    poem = await db.get(Poem, poem_id)
    if not poem:
        raise HTTPException(404, "Poem not found")
    job = await jobs.submit(db, "fix", poem_id, fix.estimate(poem), fix.make_worker(poem_id))
    return {"job_id": job.id}


@router.post("/jobs/{job_id}/apply")
async def apply_fix(job_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    job = await db.get(AiJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.kind != "fix" or job.status != "done":
        raise HTTPException(400, "Only a finished fix job can be applied")
    result = json.loads(job.result)
    poem = (await db.execute(select(Poem).options(selectinload(Poem.tags)).where(Poem.id == job.poem_id))).scalar_one_or_none()
    if not poem:
        raise HTTPException(404, "Poem not found")
    if result["applied"] or fix.source_hash(poem.title, poem.body) != result["source_hash"]:
        raise HTTPException(409, "Already applied or the poem changed after the job")
    unchanged = result["corrected_title"] == poem.title and result["corrected_body"] == poem.body
    if not unchanged:
        await snapshot_poem(db, poem)
        poem.title = result["corrected_title"]
        poem.body = result["corrected_body"]
    result["applied"] = True
    job.result = json.dumps(result, ensure_ascii=False)
    await db.commit()
    if unchanged:
        return {"ok": True, "unchanged": True}
    await db.refresh(poem)
    return {"ok": True, "poem": _poem_to_dict(poem)}
