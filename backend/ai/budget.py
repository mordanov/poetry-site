"""Cost estimates and the daily spending / call-count limits (UTC days)."""
from datetime import datetime
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai.config import get_settings
from models import AiJob

CHARS_PER_TOKEN = 3  # rough figure for Russian text


def estimate_text_cost(role: Literal["fix", "critic"], chars_in: int, max_out_tokens: int) -> float:
    s = get_settings()
    price_in, price_out = (s.price_fix_in, s.price_fix_out) if role == "fix" else (s.price_critic_in, s.price_critic_out)
    return (chars_in / CHARS_PER_TOKEN) * price_in / 1e6 + max_out_tokens * price_out / 1e6


def estimate_image_cost() -> float:
    return get_settings().price_image


async def usage_today(db: AsyncSession) -> dict:
    day_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    jobs = (await db.execute(select(AiJob).where(AiJob.created_at >= day_start))).scalars().all()
    spent = sum(j.estimated_usd if j.status in ("queued", "running") else j.cost_usd for j in jobs)
    s = get_settings()
    return {"spent_usd": spent, "budget_usd": s.daily_budget_usd, "calls": len(jobs), "max_calls": s.daily_max_calls}


async def check_budget(db: AsyncSession, estimated_usd: float) -> None:
    u = await usage_today(db)
    if u["spent_usd"] + estimated_usd > u["budget_usd"]:
        raise HTTPException(429, "Daily AI budget exceeded")
    if u["calls"] + 1 > u["max_calls"]:
        raise HTTPException(429, "Daily AI call limit exceeded")
