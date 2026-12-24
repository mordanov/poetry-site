"""Tests for the AI advice feature (OpenAI is always mocked)"""
import os
import bcrypt
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

os.environ['DATABASE_URL'] = 'sqlite+aiosqlite:///:memory:'
os.environ['UPLOADS_DIR'] = '/tmp/test_uploads'
os.environ['SECRET_KEY'] = 'test-secret-key'
os.environ['POET_NAME'] = 'Test Poet'

from main import app
from database import Base, get_db
from models import Admin, Poem

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def override_get_db():
    async with TestingSessionLocal() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db


@pytest_asyncio.fixture(autouse=True)
async def setup_database():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def db_session():
    async with TestingSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_token(client, db_session):
    password = "secret123"
    db_session.add(Admin(username="admin", password_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()))
    await db_session.commit()
    response = await client.post("/api/auth/login", data={"username": "admin", "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


# ── Task 1: settings, Leonardo removal ───────────────────────────────────────

def test_settings_defaults_and_overrides(monkeypatch):
    from ai.config import get_settings
    monkeypatch.delenv("AI_DAILY_BUDGET_USD", raising=False)
    monkeypatch.delenv("AI_DAILY_MAX_CALLS", raising=False)
    s = get_settings()
    assert s.daily_budget_usd == 1.0
    assert s.daily_max_calls == 30
    monkeypatch.setenv("AI_DAILY_BUDGET_USD", "2.5")
    assert get_settings().daily_budget_usd == 2.5


@pytest.mark.asyncio
async def test_webhook_route_removed(client):
    r = await client.post("/api/webhooks/leonardo/image-generated", json={})
    assert r.status_code == 404


# ── Task 2: models and budget ────────────────────────────────────────────────
from datetime import datetime, timedelta
from fastapi import HTTPException
from models import AiJob


def _job(**kw):
    base = dict(kind="fix", status="done", cost_usd=0.0, estimated_usd=0.0,
                input_tokens=0, output_tokens=0)
    base.update(kw)
    return AiJob(**base)


@pytest.mark.asyncio
async def test_usage_today_counts_only_today(db_session):
    from ai.budget import usage_today
    db_session.add(_job(cost_usd=0.4))
    db_session.add(_job(cost_usd=9.0, created_at=datetime.utcnow() - timedelta(days=1, hours=1)))
    await db_session.commit()
    u = await usage_today(db_session)
    assert u["spent_usd"] == pytest.approx(0.4)
    assert u["calls"] == 1


@pytest.mark.asyncio
async def test_usage_uses_estimate_for_running_and_cost_for_done(db_session):
    from ai.budget import usage_today
    db_session.add(_job(status="running", cost_usd=0.0, estimated_usd=0.3))
    db_session.add(_job(status="queued", estimated_usd=0.2))
    db_session.add(_job(status="done", cost_usd=0.1, estimated_usd=5.0))
    await db_session.commit()
    u = await usage_today(db_session)
    assert u["spent_usd"] == pytest.approx(0.6)
    assert u["calls"] == 3
    assert u["budget_usd"] == 1.0 and u["max_calls"] == 30


@pytest.mark.asyncio
async def test_check_budget_rejects_over_budget(db_session):
    from ai.budget import check_budget
    db_session.add(_job(cost_usd=0.9))
    await db_session.commit()
    with pytest.raises(HTTPException) as e:
        await check_budget(db_session, 0.2)
    assert e.value.status_code == 429
    await check_budget(db_session, 0.05)  # fits


@pytest.mark.asyncio
async def test_check_budget_rejects_over_call_cap(db_session, monkeypatch):
    from ai.budget import check_budget
    monkeypatch.setenv("AI_DAILY_MAX_CALLS", "2")
    db_session.add(_job())
    db_session.add(_job())
    await db_session.commit()
    with pytest.raises(HTTPException) as e:
        await check_budget(db_session, 0.0)
    assert e.value.status_code == 429


def test_estimate_text_cost(monkeypatch):
    from ai.budget import estimate_text_cost
    monkeypatch.setenv("AI_PRICE_FIX_IN_PER_1M", "3.0")
    monkeypatch.setenv("AI_PRICE_FIX_OUT_PER_1M", "6.0")
    # 3000 chars -> 1000 input tokens; 500 output tokens
    assert estimate_text_cost("fix", 3000, 500) == pytest.approx(1000 * 3 / 1e6 + 500 * 6 / 1e6)


def test_estimate_image_cost(monkeypatch):
    from ai.budget import estimate_image_cost
    monkeypatch.setenv("AI_PRICE_IMAGE_EACH", "0.07")
    assert estimate_image_cost() == pytest.approx(0.07)
