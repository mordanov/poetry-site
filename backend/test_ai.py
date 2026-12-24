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
