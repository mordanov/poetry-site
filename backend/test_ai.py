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



@pytest_asyncio.fixture(autouse=True)
async def setup_database():
    # test_main.py also overrides get_db at import time; scope ours to this module's tests
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    if previous is not None:
        app.dependency_overrides[get_db] = previous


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


# ── Task 3: job runner and endpoints ─────────────────────────────────────────
import asyncio
import json


@pytest.fixture
def ai_env(monkeypatch):
    """API key set, background jobs use the test database."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    from ai import jobs
    monkeypatch.setattr(jobs, "session_factory", TestingSessionLocal)
    return jobs


def _worker(result=None, **kw):
    from ai.jobs import Outcome

    async def w(db, job):
        return Outcome(result=result or {"ok": True}, **kw)
    return w


async def _get_job(client, token, job_id):
    return await client.get(f"/api/ai/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.asyncio
async def test_submit_runs_worker_and_stores_result(ai_env, client, db_session, admin_token):
    job = await ai_env.submit(db_session, "fix", None, 0.01,
                              _worker({"x": 1}, input_tokens=5, output_tokens=7, cost_usd=0.02))
    await ai_env.join(job.id)
    body = (await _get_job(client, admin_token, job.id)).json()
    assert body["status"] == "done"
    assert body["result"] == {"x": 1}
    assert body["cost_usd"] == pytest.approx(0.02)


@pytest.mark.asyncio
async def test_failed_worker_marks_failed_with_error(ai_env, client, db_session, admin_token):
    async def boom(db, job):
        raise RuntimeError("model exploded")

    job = await ai_env.submit(db_session, "fix", None, 0.01, boom)
    await ai_env.join(job.id)
    body = (await _get_job(client, admin_token, job.id)).json()
    assert body["status"] == "failed"
    assert "model exploded" in body["error"]
    assert body["cost_usd"] == pytest.approx(0.01)  # failed jobs are charged their estimate


@pytest.mark.asyncio
async def test_second_identical_submit_gets_409(ai_env, db_session):
    gate = asyncio.Event()

    async def slow(db, job):
        await gate.wait()
        return ai_env.Outcome(result={})

    first = await ai_env.submit(db_session, "fix", 7, 0.01, slow)
    with pytest.raises(HTTPException) as e:
        await ai_env.submit(db_session, "fix", 7, 0.01, slow)
    assert e.value.status_code == 409
    gate.set()
    await ai_env.join(first.id)


@pytest.mark.asyncio
async def test_critic_jobs_are_serialized_globally(ai_env, db_session):
    gate = asyncio.Event()

    async def slow(db, job):
        await gate.wait()
        return ai_env.Outcome(result={})

    first = await ai_env.submit(db_session, "critique", 1, 0.01, slow)
    with pytest.raises(HTTPException) as e:
        await ai_env.submit(db_session, "bootstrap", None, 0.01, slow)
    assert e.value.status_code == 409
    gate.set()
    await ai_env.join(first.id)


@pytest.mark.asyncio
async def test_missing_api_key_gives_503(ai_env, db_session, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(HTTPException) as e:
        await ai_env.submit(db_session, "fix", None, 0.01, _worker())
    assert e.value.status_code == 503


@pytest.mark.asyncio
async def test_submit_over_budget_gives_429(ai_env, db_session):
    with pytest.raises(HTTPException) as e:
        await ai_env.submit(db_session, "fix", None, 5.0, _worker())
    assert e.value.status_code == 429


@pytest.mark.asyncio
async def test_fail_interrupted_marks_active_jobs(ai_env, db_session):
    db_session.add(_job(status="running"))
    db_session.add(_job(status="queued"))
    db_session.add(_job(status="done"))
    await db_session.commit()
    assert await ai_env.fail_interrupted(db_session) == 2
    rows = (await db_session.execute(__import__("sqlalchemy").select(AiJob).where(AiJob.status == "failed"))).scalars().all()
    assert len(rows) == 2 and all(r.error == "interrupted" for r in rows)


@pytest.mark.asyncio
async def test_ai_endpoints_require_admin(client):
    assert (await client.get("/api/ai/jobs/1")).status_code == 401
    assert (await client.get("/api/ai/usage")).status_code == 401


@pytest.mark.asyncio
async def test_job_not_found_404(client, admin_token):
    assert (await _get_job(client, admin_token, 999)).status_code == 404


@pytest.mark.asyncio
async def test_usage_endpoint(client, admin_token):
    r = await client.get("/api/ai/usage", headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 200
    assert set(r.json()) == {"spent_usd", "budget_usd", "calls", "max_calls"}


# ── Task 4: client parsing and snapshot helper ───────────────────────────────

def test_parse_json_text_plain():
    from ai.client import parse_json_text
    assert parse_json_text('{"a": 1}') == {"a": 1}


def test_parse_json_text_strips_code_fence():
    from ai.client import parse_json_text
    assert parse_json_text('```json\n{"a": "б"}\n```') == {"a": "б"}


@pytest.mark.parametrize("text", ["not json", "", "[1, 2]"])
def test_parse_json_text_invalid_raises_ai_error(text):
    from ai.client import parse_json_text, AiError
    with pytest.raises(AiError):
        parse_json_text(text)


@pytest.mark.asyncio
async def test_snapshot_poem_adds_next_version(db_session):
    from sqlalchemy import select
    from models import PoemVersion
    from routers.poems import snapshot_poem
    poem = Poem(title="t", body="old", image_filename="a.jpg")
    db_session.add(poem)
    await db_session.commit()
    await snapshot_poem(db_session, poem)
    await snapshot_poem(db_session, poem)
    await db_session.commit()
    versions = (await db_session.execute(
        select(PoemVersion).where(PoemVersion.poem_id == poem.id).order_by(PoemVersion.version_number))).scalars().all()
    assert [v.version_number for v in versions] == [1, 2]
    assert versions[0].body == "old" and versions[0].image_filename == "a.jpg"


# ── Task 5: image ────────────────────────────────────────────────────────────
import io
from PIL import Image as PILImage


def _png(size=(200, 100)) -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", size, (10, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _make_poem(db, **kw):
    poem = Poem(title=kw.pop("title", "Осень"), body=kw.pop("body", "Листья падают\nтихо"), **kw)
    db.add(poem)
    await db.commit()
    await db.refresh(poem)
    return poem


def _fake_image(monkeypatch, data=None, before=None):
    from ai import client
    calls = []

    async def fake(model, prompt, timeout=120):
        calls.append((model, prompt))
        if before:
            await before()
        return client.ImageResult(image_bytes=data if data is not None else _png(), input_tokens=None, output_tokens=None)
    monkeypatch.setattr(client, "generate_image", fake)
    return calls


@pytest.mark.asyncio
async def test_image_job_saves_file_and_snapshots_old_image(ai_env, client, db_session, admin_token, monkeypatch):
    from sqlalchemy import select
    from models import PoemVersion
    poem = await _make_poem(db_session, image_filename="old.jpg")
    calls = _fake_image(monkeypatch)
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    assert r.status_code == 202
    await ai_env.join(r.json()["job_id"])
    body = (await _get_job(client, admin_token, r.json()["job_id"])).json()
    assert body["status"] == "done", body
    await db_session.refresh(poem)
    assert poem.image_filename.startswith(poem.uuid) and poem.image_filename.endswith(".jpg")
    assert os.path.exists(os.path.join(os.environ["UPLOADS_DIR"], poem.image_filename))
    v = (await db_session.execute(select(PoemVersion).where(PoemVersion.poem_id == poem.id))).scalars().all()
    assert [x.image_filename for x in v] == ["old.jpg"]
    assert "Листья падают" in calls[0][1] and "Осень" in calls[0][1]


@pytest.mark.asyncio
async def test_image_job_cost_is_price_image(ai_env, client, db_session, admin_token, monkeypatch):
    monkeypatch.setenv("AI_PRICE_IMAGE_EACH", "0.07")
    poem = await _make_poem(db_session)
    _fake_image(monkeypatch)
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    await ai_env.join(r.json()["job_id"])
    assert (await _get_job(client, admin_token, r.json()["job_id"])).json()["cost_usd"] == pytest.approx(0.07)


@pytest.mark.asyncio
async def test_image_job_poem_deleted_mid_job_fails(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)

    async def delete_poem():
        async with TestingSessionLocal() as s:
            await s.delete(await s.get(Poem, poem.id))
            await s.commit()
    _fake_image(monkeypatch, before=delete_poem)
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    await ai_env.join(r.json()["job_id"])
    assert (await _get_job(client, admin_token, r.json()["job_id"])).json()["status"] == "failed"


@pytest.mark.asyncio
async def test_image_endpoint_unknown_poem_404(ai_env, client, admin_token):
    r = await client.post("/api/ai/poems/999/image", headers=_auth(admin_token))
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_image_invalid_bytes_fails_cleanly(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    _fake_image(monkeypatch, data=b"not an image")
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    await ai_env.join(r.json()["job_id"])
    body = (await _get_job(client, admin_token, r.json()["job_id"])).json()
    assert body["status"] == "failed" and body["error"]
    await db_session.refresh(poem)
    assert poem.image_filename is None


# ── Task 6: grammar fix ──────────────────────────────────────────────────────

def _fake_chat(monkeypatch, data, tokens=(1000, 500)):
    from ai import client
    calls = []

    async def fake(model, system, user, timeout=90):
        calls.append((model, system, user))
        return client.ChatResult(data=data, input_tokens=tokens[0], output_tokens=tokens[1])
    monkeypatch.setattr(client, "chat_json", fake)
    return calls


FIX_REPLY = {
    "corrected_title": "Осень",
    "corrected_body": "Листья падают,\nтихо спят",
    "changes": [{"before": "Листья падают", "after": "Листья падают,", "reason": "запятая"}],
}


async def _run_fix(client, token, poem_id, ai_env):
    r = await client.post(f"/api/ai/poems/{poem_id}/fix", headers=_auth(token))
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    await ai_env.join(job_id)
    return job_id


@pytest.mark.asyncio
async def test_fix_job_returns_changes_without_touching_poem(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    calls = _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    body = (await _get_job(client, admin_token, job_id)).json()
    assert body["status"] == "done"
    assert body["result"]["changes"] == FIX_REPLY["changes"]
    assert body["result"]["applied"] is False
    assert body["cost_usd"] > 0
    await db_session.refresh(poem)
    assert poem.body == "Листья падают\nтихо спят"
    assert "Листья падают" in calls[0][2]


@pytest.mark.asyncio
async def test_apply_creates_version_and_updates_poem(ai_env, client, db_session, admin_token, monkeypatch):
    from sqlalchemy import select
    from models import PoemVersion
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    r = await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    await db_session.refresh(poem)
    assert poem.body == FIX_REPLY["corrected_body"]  # line breaks kept byte for byte
    versions = (await db_session.execute(select(PoemVersion).where(PoemVersion.poem_id == poem.id))).scalars().all()
    assert [v.body for v in versions] == ["Листья падают\nтихо спят"]
    assert (await _get_job(client, admin_token, job_id)).json()["result"]["applied"] is True


@pytest.mark.asyncio
async def test_apply_conflict_when_poem_edited_after_job(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    poem.body = "совсем другой текст"
    await db_session.commit()
    r = await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_apply_twice_conflicts(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    assert (await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))).status_code == 200
    assert (await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))).status_code == 409


@pytest.mark.asyncio
async def test_apply_rejects_non_fix_job(ai_env, client, db_session, admin_token):
    db_session.add(_job(kind="image", status="done"))
    await db_session.commit()
    r = await client.post("/api/ai/jobs/1/apply", headers=_auth(admin_token))
    assert r.status_code == 400
    assert (await client.post("/api/ai/jobs/99/apply", headers=_auth(admin_token))).status_code == 404


@pytest.mark.asyncio
async def test_apply_unchanged_creates_no_version(ai_env, client, db_session, admin_token, monkeypatch):
    from sqlalchemy import select
    from models import PoemVersion
    poem = await _make_poem(db_session, title="Осень", body="Всё верно")
    _fake_chat(monkeypatch, {"corrected_title": "Осень", "corrected_body": "Всё верно", "changes": []})
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    r = await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))
    assert r.status_code == 200 and r.json()["unchanged"] is True
    versions = (await db_session.execute(select(PoemVersion))).scalars().all()
    assert versions == []


@pytest.mark.asyncio
async def test_fix_invalid_reply_fails_job(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    _fake_chat(monkeypatch, {"unexpected": 1})
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    assert (await _get_job(client, admin_token, job_id)).json()["status"] == "failed"


# ── Task 7: critic ───────────────────────────────────────────────────────────
from models import CriticSummary, PoemCritique

CRITIQUE_REPLY = {
    "structure": {"score": 7, "comment": "ритм ровный"},
    "style": {"score": 6, "comment": "штампы"},
    "imagery": {"score": 8, "comment": "свежо"},
    "strengths": ["образ осени"], "weaknesses": ["финал"], "advice": ["сократить"],
    "in_context": "как раньше", "updated_summary": "UPDATED",
}


def _critic_chat(monkeypatch, critique=None):
    """Route fake model replies by system prompt; returns the list of calls (system, user)."""
    from ai import client, prompts
    calls = []

    async def fake(model, system, user, timeout=90):
        calls.append((system, user))
        if system == prompts.SUMMARY_BATCH_SYSTEM:
            return client.ChatResult({"summary": "BATCH"}, 100, 50)
        if system == prompts.SUMMARY_MERGE_SYSTEM:
            return client.ChatResult({"summary": "MERGED"}, 100, 50)
        if system == prompts.CRITIC_SYSTEM:
            return client.ChatResult(critique if critique is not None else CRITIQUE_REPLY, 100, 50)
        raise AssertionError("unexpected prompt")
    monkeypatch.setattr(client, "chat_json", fake)
    return calls


async def _seed_summary(db, covered=(), version=1, text="SUMMARY"):
    import json as _j
    db.add(CriticSummary(version=version, summary=text, covered_poem_ids=_j.dumps(list(covered))))
    await db.commit()


async def _bootstrap(client, token, ai_env):
    r = await client.post("/api/ai/critic/bootstrap", headers=_auth(token))
    if r.status_code != 202:
        return r, None
    await ai_env.join(r.json()["job_id"])
    return r, (await _get_job(client, token, r.json()["job_id"])).json()


async def _summary(client, token):
    return (await client.get("/api/ai/critic/summary", headers=_auth(token)))


def test_batch_poems_splits_by_size():
    from ai.critic import batch_poems
    poems = [(i, "t", "x" * 10) for i in range(5)]  # 11 chars each
    batches = batch_poems(poems, max_chars=25)
    assert [len(b) for b in batches] == [2, 2, 1]


def test_batch_poems_oversized_poem_gets_own_batch():
    from ai.critic import batch_poems
    poems = [(1, "t", "a"), (2, "t", "x" * 100), (3, "t", "b")]
    batches = batch_poems(poems, max_chars=20)
    assert [[p[0] for p in b] for b in batches] == [[1], [2], [3]]


@pytest.mark.asyncio
async def test_bootstrap_excludes_drafts_and_creates_summary_v1(ai_env, client, db_session, admin_token, monkeypatch):
    p1 = await _make_poem(db_session, title="Один", body="первый")
    p2 = await _make_poem(db_session, title="Два", body="второй")
    d = await _make_poem(db_session, title="Черновик", body="секрет", is_draft=True)
    calls = _critic_chat(monkeypatch)
    _, job = await _bootstrap(client, admin_token, ai_env)
    assert job["status"] == "done", job
    s = (await _summary(client, admin_token)).json()
    assert s["version"] == 1 and s["summary"] == "BATCH" and s["covered_count"] == 2
    assert all("секрет" not in user for _, user in calls)
    row = (await db_session.execute(__import__("sqlalchemy").select(CriticSummary))).scalar_one()
    assert sorted(json.loads(row.covered_poem_ids)) == sorted([p1.id, p2.id])
    assert d.id not in json.loads(row.covered_poem_ids)


@pytest.mark.asyncio
async def test_bootstrap_catches_up_only_uncovered_poems(ai_env, client, db_session, admin_token, monkeypatch):
    p1 = await _make_poem(db_session, body="первый")
    calls = _critic_chat(monkeypatch)
    await _bootstrap(client, admin_token, ai_env)
    was_draft = await _make_poem(db_session, body="бывший черновик", is_draft=True)
    new = await _make_poem(db_session, body="новый стих")
    was_draft.is_draft = False
    await db_session.commit()
    calls.clear()
    _, job = await _bootstrap(client, admin_token, ai_env)
    assert job["status"] == "done", job
    s = (await _summary(client, admin_token)).json()
    assert s["version"] == 2 and s["covered_count"] == 3 and s["summary"] == "MERGED"
    texts = " ".join(u for _, u in calls)
    assert "новый стих" in texts and "бывший черновик" in texts
    assert "первый" not in texts  # already covered, not re-sent
    assert "BATCH" in texts  # previous summary goes into the merge


@pytest.mark.asyncio
async def test_bootstrap_oversized_poem_is_not_lost(ai_env, client, db_session, admin_token, monkeypatch):
    big = await _make_poem(db_session, body="я" * 40000)
    small = await _make_poem(db_session, body="короткий")
    calls = _critic_chat(monkeypatch)
    _, job = await _bootstrap(client, admin_token, ai_env)
    assert job["status"] == "done", job
    assert (await _summary(client, admin_token)).json()["covered_count"] == 2
    assert len(calls) == 3  # two batches + one merge


@pytest.mark.asyncio
async def test_bootstrap_without_published_poems_409_and_no_openai_call(ai_env, client, db_session, admin_token, monkeypatch):
    await _make_poem(db_session, is_draft=True)
    calls = _critic_chat(monkeypatch)
    r, _ = await _bootstrap(client, admin_token, ai_env)
    assert r.status_code == 409
    assert calls == []


@pytest.mark.asyncio
async def test_critique_without_summary_409(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    calls = _critic_chat(monkeypatch)
    r = await client.post(f"/api/ai/poems/{poem.id}/critique", headers=_auth(admin_token))
    assert r.status_code == 409
    assert calls == []


async def _critique(client, token, poem_id, ai_env):
    r = await client.post(f"/api/ai/poems/{poem_id}/critique", headers=_auth(token))
    assert r.status_code == 202, r.text
    await ai_env.join(r.json()["job_id"])
    return (await _get_job(client, token, r.json()["job_id"])).json()


@pytest.mark.asyncio
async def test_critique_new_published_poem_updates_summary(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    await _seed_summary(db_session)
    calls = _critic_chat(monkeypatch)
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "done", job
    assert "update_summary: true" in calls[0][1] and "SUMMARY" in calls[0][1]
    s = (await _summary(client, admin_token)).json()
    assert s["version"] == 2 and s["summary"] == "UPDATED" and s["covered_count"] == 1
    crit = (await client.get(f"/api/ai/poems/{poem.id}/critiques", headers=_auth(admin_token))).json()
    assert len(crit) == 1 and crit[0]["summary_version"] == 1
    assert crit[0]["critique"]["structure"]["score"] == 7


@pytest.mark.asyncio
async def test_critique_covered_poem_does_not_update_summary(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    await _seed_summary(db_session, covered=[poem.id])
    calls = _critic_chat(monkeypatch)
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "done", job
    assert "update_summary: false" in calls[0][1]
    assert (await _summary(client, admin_token)).json()["version"] == 1


@pytest.mark.asyncio
async def test_critique_of_draft_does_not_update_summary(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, is_draft=True)
    await _seed_summary(db_session)
    _critic_chat(monkeypatch)
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "done", job
    s = (await _summary(client, admin_token)).json()
    assert s["version"] == 1 and s["covered_count"] == 0


@pytest.mark.asyncio
async def test_deleted_poem_stays_in_summary(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    _critic_chat(monkeypatch)
    await _bootstrap(client, admin_token, ai_env)
    await db_session.delete(await db_session.get(Poem, poem.id))
    await db_session.commit()
    s = (await _summary(client, admin_token)).json()
    assert s["version"] == 1 and s["covered_count"] == 1


@pytest.mark.asyncio
async def test_critic_invalid_json_fails_job(ai_env, client, db_session, admin_token, monkeypatch):
    from ai import client as ai_client
    poem = await _make_poem(db_session)
    await _seed_summary(db_session)

    async def bad(model, system, user, timeout=90):
        raise ai_client.AiError("model returned invalid JSON")
    monkeypatch.setattr(ai_client, "chat_json", bad)
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "failed" and "invalid JSON" in job["error"]


@pytest.mark.asyncio
async def test_critic_reply_without_scores_fails_job(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    await _seed_summary(db_session)
    _critic_chat(monkeypatch, critique={"hello": 1})
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "failed"


@pytest.mark.asyncio
async def test_critiques_not_tied_to_poem_versions(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session)
    await _seed_summary(db_session, covered=[poem.id])
    _critic_chat(monkeypatch)
    await _critique(client, admin_token, poem.id, ai_env)
    r = await client.put(f"/api/poems/{poem.id}", json={"body": "новый текст"}, headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    crit = (await client.get(f"/api/ai/poems/{poem.id}/critiques", headers=_auth(admin_token))).json()
    assert len(crit) == 1


@pytest.mark.asyncio
async def test_summary_404_when_none(client, admin_token):
    assert (await _summary(client, admin_token)).status_code == 404


# ── Final review fixes ───────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def fk_on():
    """Enforce foreign keys like PostgreSQL does (SQLite ignores them by default)."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
    yield
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=OFF")


@pytest.mark.asyncio
async def test_failing_final_commit_marks_job_failed_not_stuck(ai_env, client, db_session, admin_token, fk_on):
    async def bad_fk(db, job):
        db.add(PoemCritique(poem_id=999, summary_version=1, text="{}"))  # poem 999 does not exist
        return ai_env.Outcome(result={})

    job = await ai_env.submit(db_session, "fix", None, 0.01, bad_fk)
    await ai_env.join(job.id)
    body = (await _get_job(client, admin_token, job.id)).json()
    assert body["status"] == "failed", body
    # the critic slot is free again
    job2 = await ai_env.submit(db_session, "critique", None, 0.01, _worker())
    await ai_env.join(job2.id)


@pytest.mark.asyncio
async def test_critique_poem_deleted_mid_job_fails_cleanly(ai_env, client, db_session, admin_token, monkeypatch, fk_on):
    from ai import client as ai_client
    poem = await _make_poem(db_session)
    await _seed_summary(db_session)

    async def fake(model, system, user, timeout=90):
        async with TestingSessionLocal() as s:
            await s.delete(await s.get(Poem, poem.id))
            await s.commit()
        return ai_client.ChatResult(CRITIQUE_REPLY, 10, 10)
    monkeypatch.setattr(ai_client, "chat_json", fake)
    job = await _critique(client, admin_token, poem.id, ai_env)
    assert job["status"] == "failed"
    assert (await _summary(client, admin_token)).json()["version"] == 1


# ── Latest fix proposal survives page reloads ────────────────────────────────

async def _latest_fix(client, token, poem_id):
    return await client.get(f"/api/ai/poems/{poem_id}/fix/latest", headers=_auth(token))


@pytest.mark.asyncio
async def test_latest_fix_returns_proposal(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    r = await _latest_fix(client, admin_token, poem.id)
    assert r.status_code == 200
    body = r.json()
    assert body["job_id"] == job_id and body["applied"] is False and body["stale"] is False
    assert body["result"]["changes"] == FIX_REPLY["changes"]


@pytest.mark.asyncio
async def test_latest_fix_is_stale_after_poem_edit(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    await _run_fix(client, admin_token, poem.id, ai_env)
    poem.body = "другой текст"
    await db_session.commit()
    assert (await _latest_fix(client, admin_token, poem.id)).json()["stale"] is True


@pytest.mark.asyncio
async def test_latest_fix_marks_applied(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    job_id = await _run_fix(client, admin_token, poem.id, ai_env)
    await client.post(f"/api/ai/jobs/{job_id}/apply", headers=_auth(admin_token))
    assert (await _latest_fix(client, admin_token, poem.id)).json()["applied"] is True


@pytest.mark.asyncio
async def test_latest_fix_picks_newest_job(ai_env, client, db_session, admin_token, monkeypatch):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    await _run_fix(client, admin_token, poem.id, ai_env)
    second = await _run_fix(client, admin_token, poem.id, ai_env)
    assert (await _latest_fix(client, admin_token, poem.id)).json()["job_id"] == second


@pytest.mark.asyncio
async def test_latest_fix_404_when_none_or_unknown_poem(client, db_session, admin_token):
    poem = await _make_poem(db_session)
    assert (await _latest_fix(client, admin_token, poem.id)).status_code == 404
    assert (await _latest_fix(client, admin_token, 999)).status_code == 404


# ── Telegram notifications ───────────────────────────────────────────────────

@pytest.fixture
def sent(monkeypatch):
    """Records notify.fire calls as (text, photo_path)."""
    import notify
    monkeypatch.setenv("SITE_URL", "https://s.ru")
    calls = []
    monkeypatch.setattr(notify, "fire", lambda text, photo_path=None: calls.append((text, photo_path)))
    return calls


@pytest.mark.asyncio
async def test_done_job_notifies_with_link(ai_env, client, db_session, admin_token, monkeypatch, sent):
    poem = await _make_poem(db_session, title="Осень", body="Листья падают\nтихо спят")
    _fake_chat(monkeypatch, FIX_REPLY)
    await _run_fix(client, admin_token, poem.id, ai_env)
    (text, photo), = sent
    assert photo is None
    assert "Листья падают → Листья падают, (запятая)" in text
    assert text.startswith("AI · fix · «Осень»")
    assert text.endswith(f"https://s.ru/poems/{poem.uuid}")
    assert len(text) <= 1000


@pytest.mark.asyncio
async def test_image_job_sends_photo(ai_env, client, db_session, admin_token, monkeypatch, sent):
    poem = await _make_poem(db_session)
    _fake_image(monkeypatch)
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    await ai_env.join(r.json()["job_id"])
    await db_session.refresh(poem)
    (text, photo), = sent
    assert photo == os.path.join(os.environ["UPLOADS_DIR"], poem.image_filename)
    assert f"/poems/{poem.uuid}" in text


@pytest.mark.asyncio
async def test_failed_job_notifies_error(ai_env, db_session, sent):
    poem = await _make_poem(db_session)

    async def boom(db, job):
        raise RuntimeError("model exploded")

    job = await ai_env.submit(db_session, "fix", poem.id, 0.01, boom)
    await ai_env.join(job.id)
    (text, photo), = sent
    assert "Ошибка: model exploded" in text and photo is None
    assert f"/poems/{poem.uuid}" in text


@pytest.mark.asyncio
async def test_bootstrap_job_has_no_link(ai_env, client, db_session, admin_token, monkeypatch, sent):
    await _make_poem(db_session, body="первый")
    _critic_chat(monkeypatch)
    _, job = await _bootstrap(client, admin_token, ai_env)
    assert job["status"] == "done"
    (text, _), = sent
    assert "Полный анализ" in text and "http" not in text


@pytest.mark.asyncio
async def test_job_with_deleted_poem_does_not_crash(ai_env, client, db_session, admin_token, monkeypatch, sent):
    poem = await _make_poem(db_session)

    async def delete_poem():
        async with TestingSessionLocal() as s:
            await s.delete(await s.get(Poem, poem.id))
            await s.commit()
    _fake_image(monkeypatch, before=delete_poem)
    r = await client.post(f"/api/ai/poems/{poem.id}/image", headers=_auth(admin_token))
    await ai_env.join(r.json()["job_id"])
    (text, photo), = sent
    assert "Ошибка" in text and "http" not in text and photo is None


@pytest.mark.asyncio
async def test_notify_bug_does_not_break_job(ai_env, client, db_session, admin_token, monkeypatch):
    import notify

    def boom(*a, **k):
        raise RuntimeError("telegram code bug")
    monkeypatch.setattr(notify, "fire", boom)
    job = await ai_env.submit(db_session, "fix", None, 0.01, _worker({"changes": []}))
    await ai_env.join(job.id)
    assert (await _get_job(client, admin_token, job.id)).json()["status"] == "done"
