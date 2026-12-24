"""Admin-only AI endpoints. Feature routes live next to their workers and are added per task."""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ai import critic, fix, image, jobs
from ai.budget import usage_today
from database import get_db
from models import Admin, AiJob, Poem, PoemCritique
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


@router.post("/critic/bootstrap", status_code=202)
async def critic_bootstrap(admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    summary = await critic.latest_summary(db)
    poems = await critic.uncovered_published(db, summary)
    if not poems:
        raise HTTPException(409, "Nothing to analyze: no new published poems")
    job = await jobs.submit(db, "bootstrap", None, critic.estimate_bootstrap(poems, summary), critic.make_bootstrap_worker())
    return {"job_id": job.id}


@router.post("/poems/{poem_id}/critique", status_code=202)
async def create_critique(poem_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    poem = await db.get(Poem, poem_id)
    if not poem:
        raise HTTPException(404, "Poem not found")
    summary = await critic.latest_summary(db)
    if not summary:
        raise HTTPException(409, "No critic summary yet: run the full analysis first")
    job = await jobs.submit(db, "critique", poem_id, critic.estimate_critique(poem, summary), critic.make_critique_worker(poem_id))
    return {"job_id": job.id}


@router.get("/critic/summary")
async def get_critic_summary(admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    summary = await critic.latest_summary(db)
    if not summary:
        raise HTTPException(404, "No critic summary yet")
    return {"version": summary.version, "summary": summary.summary,
            "covered_count": len(critic.covered_ids(summary)), "created_at": summary.created_at.isoformat()}


@router.get("/poems/{poem_id}/critiques")
async def get_poem_critiques(poem_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(PoemCritique).where(PoemCritique.poem_id == poem_id).order_by(PoemCritique.id.desc())
    )).scalars().all()
    return [{"id": r.id, "summary_version": r.summary_version, "critique": json.loads(r.text),
             "created_at": r.created_at.isoformat()} for r in rows]


@router.get("/poems/{poem_id}/fix/latest")
async def get_latest_fix(poem_id: int, admin: Admin = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    """Newest finished fix proposal, so it survives a page reload."""
    poem = await db.get(Poem, poem_id)
    if not poem:
        raise HTTPException(404, "Poem not found")
    job = (await db.execute(
        select(AiJob).where(AiJob.kind == "fix", AiJob.poem_id == poem_id, AiJob.status == "done")
        .order_by(AiJob.id.desc()).limit(1)
    )).scalars().first()
    if not job:
        raise HTTPException(404, "No fix proposal yet")
    result = json.loads(job.result)
    return {"job_id": job.id, "result": result, "applied": result["applied"],
            "stale": fix.source_hash(poem.title, poem.body) != result["source_hash"]}
