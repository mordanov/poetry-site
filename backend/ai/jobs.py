"""Background AI jobs: one ai_jobs row per call, worker runs as an asyncio task in this process."""
import asyncio
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

import database
import notify
from ai.budget import check_budget, usage_today
from ai.config import get_settings
from models import AiJob, Poem

log = logging.getLogger("ai.jobs")

# Tests replace this with their own session factory.
session_factory = database.AsyncSessionLocal

_ACTIVE = ("queued", "running")
_CRITIC_KINDS = ("critique", "bootstrap")
_tasks: dict[int, asyncio.Task] = {}
_submit_lock = asyncio.Lock()


@dataclass
class Outcome:
    result: dict
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


Worker = Callable[[AsyncSession, AiJob], Awaitable[Outcome]]


async def _check_concurrency(db: AsyncSession, kind: str, poem_id: int | None) -> None:
    q = select(AiJob.id).where(AiJob.status.in_(_ACTIVE))
    if kind in _CRITIC_KINDS:
        q = q.where(AiJob.kind.in_(_CRITIC_KINDS))
    else:
        q = q.where(AiJob.kind == kind, AiJob.poem_id == poem_id)
    if (await db.execute(q.limit(1))).first():
        raise HTTPException(409, "A similar AI job is already running")


async def submit(db: AsyncSession, kind: str, poem_id: int | None, estimated_usd: float, worker: Worker) -> AiJob:
    if not get_settings().api_key:
        raise HTTPException(503, "OPENAI_API_KEY is not configured")
    async with _submit_lock:  # guard + insert must not interleave with another submit
        await check_budget(db, estimated_usd)
        await _check_concurrency(db, kind, poem_id)
        job = AiJob(kind=kind, poem_id=poem_id, status="queued", estimated_usd=estimated_usd)
        db.add(job)
        await db.commit()
        await db.refresh(job)
    _tasks[job.id] = asyncio.create_task(_run(job.id, worker))
    return job


async def _run(job_id: int, worker: Worker) -> None:
    async with session_factory() as db:
        job = await db.get(AiJob, job_id)
        job.status = "running"
        await db.commit()
        try:
            outcome = await worker(db, job)
            job.status = "done"
            job.result = json.dumps(outcome.result, ensure_ascii=False)
            job.input_tokens = outcome.input_tokens
            job.output_tokens = outcome.output_tokens
            job.cost_usd = outcome.cost_usd
            job.finished_at = datetime.utcnow()
            await db.commit()  # inside the try: a failing commit must not leave the job "running"
        except Exception as e:  # any worker or commit failure ends as a failed job, never a crash
            await db.rollback()
            log.warning("AI job %s failed: %s", job_id, type(e).__name__)
            job = await db.get(AiJob, job_id)
            job.status = "failed"
            job.error = str(e) or type(e).__name__
            job.cost_usd = job.estimated_usd  # OpenAI may already have charged; count the estimate
            job.finished_at = datetime.utcnow()
            await db.commit()
        await _announce(db, job_id)
    _tasks.pop(job_id, None)


async def _announce(db: AsyncSession, job_id: int) -> None:
    """Tell the Telegram channel how the job ended. Never raises: the job is already saved."""
    try:
        job = await db.get(AiJob, job_id)
        await db.refresh(job)
        poem = await db.get(Poem, job.poem_id) if job.poem_id else None
        usage = await usage_today(db)
        text = notify.format_ai(
            job.kind, job.status, json.loads(job.result) if job.result else None, job.error, job.cost_usd,
            poem.title or "Без названия" if poem else None, usage["spent_usd"], usage["budget_usd"],
        )
        photo = None
        if job.kind == "image" and job.status == "done":
            photo = os.path.join(database.UPLOADS_DIR, json.loads(job.result)["image_filename"])
        notify.fire(notify.compose(text, notify.poem_url(poem.uuid) if poem else None), photo)
    except Exception as e:
        log.warning("AI job %s: notification failed: %s", job_id, type(e).__name__)


async def join(job_id: int) -> None:
    task = _tasks.get(job_id)
    if task:
        await task


async def fail_interrupted(db: AsyncSession) -> int:
    res = await db.execute(
        update(AiJob).where(AiJob.status.in_(_ACTIVE))
        .values(status="failed", error="interrupted", finished_at=datetime.utcnow())
    )
    await db.commit()
    return res.rowcount
