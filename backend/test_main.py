"""Unit tests for backend API endpoints"""
import os
import bcrypt
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

# Must be set before importing app/database
os.environ['DATABASE_URL'] = 'sqlite+aiosqlite:///:memory:'
os.environ['UPLOADS_DIR'] = '/tmp/test_uploads'
os.environ['SECRET_KEY'] = 'test-secret-key'
os.environ['POET_NAME'] = 'Test Poet'

from main import app
from database import Base, get_db
from models import Admin, Poem, About, Comment

# ── Async test engine ─────────────────────────────────────────────────────────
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

# ── Fixtures ──────────────────────────────────────────────────────────────────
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

# ─── Health Check Tests ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_check(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

# ─── Config Tests ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_config(client):
    response = await client.get("/api/config")
    assert response.status_code == 200
    data = response.json()
    assert data["poet_name"] == "Test Poet"

# ─── About Tests ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_about_empty(client):
    response = await client.get("/api/about")
    assert response.status_code == 200
    assert response.json() == {}

@pytest.mark.asyncio
async def test_get_about_with_data(client, db_session):
    db_session.add(About(id=1, name="Test Poet", bio="Test biography"))
    await db_session.commit()

    response = await client.get("/api/about")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Test Poet"
    assert data["bio"] == "Test biography"

# ─── Poems Tests ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_poems_empty(client):
    response = await client.get("/api/poems")
    assert response.status_code == 200
    data = response.json()
    assert data["poems"] == []
    assert data["total"] == 0

@pytest.mark.asyncio
async def test_get_poems_with_data(client, db_session):
    import uuid
    db_session.add(Poem(uuid=str(uuid.uuid4()), title="Test Poem", body="Body", is_draft=False))
    await db_session.commit()

    response = await client.get("/api/poems")
    assert response.status_code == 200
    data = response.json()
    assert len(data["poems"]) == 1
    assert data["poems"][0]["title"] == "Test Poem"

@pytest.mark.asyncio
async def test_draft_poems_not_visible_to_public(client, db_session):
    import uuid
    db_session.add(Poem(uuid=str(uuid.uuid4()), title="Draft", body="Draft", is_draft=True))
    await db_session.commit()

    response = await client.get("/api/poems")
    assert response.status_code == 200
    assert response.json()["poems"] == []

# ─── Tags Tests ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_tags_empty(client):
    response = await client.get("/api/poems/tags")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

# ─── Database Model Tests ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_poem_model_creation(db_session):
    import uuid
    from sqlalchemy import select
    db_session.add(Poem(uuid=str(uuid.uuid4()), title="Model Test", body="Testing ORM", is_draft=False))
    await db_session.commit()
    result = await db_session.execute(select(Poem).where(Poem.title == "Model Test"))
    p = result.scalar_one_or_none()
    assert p is not None
    assert p.body == "Testing ORM"

@pytest.mark.asyncio
async def test_about_model_creation(db_session):
    from sqlalchemy import select
    db_session.add(About(id=1, name="ORM Poet", bio="ORM Test"))
    await db_session.commit()
    result = await db_session.execute(select(About).where(About.id == 1))
    about = result.scalar_one_or_none()
    assert about is not None
    assert about.name == "ORM Poet"

@pytest.mark.asyncio
async def test_admin_model_creation(db_session):
    from sqlalchemy import select
    db_session.add(Admin(username="testadmin", password_hash="hashed"))
    await db_session.commit()
    result = await db_session.execute(select(Admin).where(Admin.username == "testadmin"))
    admin = result.scalar_one_or_none()
    assert admin is not None
    assert admin.password_hash == "hashed"

# ─── Comment Model Tests ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_comment_model_creation(db_session):
    import uuid
    from sqlalchemy import select
    poem = Poem(uuid=str(uuid.uuid4()), title="Poem", body="Test", is_draft=False)
    db_session.add(poem)
    await db_session.flush()

    db_session.add(Comment(poem_id=poem.id, author="User", body="Great!"))
    await db_session.commit()

    result = await db_session.execute(select(Comment).where(Comment.author == "User"))
    c = result.scalar_one_or_none()
    assert c is not None
    assert c.body == "Great!"


@pytest.mark.asyncio
async def test_get_all_comments_for_admin(client, db_session, admin_token):
    import uuid

    poem = Poem(uuid=str(uuid.uuid4()), title="Visible Poem", body="Body", is_draft=False)
    db_session.add(poem)
    await db_session.flush()
    db_session.add(Comment(poem_id=poem.id, author="Reader", body="Powerful reflection"))
    await db_session.commit()

    response = await client.get(
        "/api/comments/admin/all",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data) == 1
    assert data[0]["poem_id"] == poem.id
    assert data[0]["poem_uuid"] == poem.uuid
    assert data[0]["poem_title"] == "Visible Poem"
    assert data[0]["author"] == "Reader"

# ─── Data Integrity Tests ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_poem_delete_cascade(db_session):
    import uuid
    from sqlalchemy import select
    poem = Poem(uuid=str(uuid.uuid4()), title="To Delete", body="Test", is_draft=False)
    db_session.add(poem)
    await db_session.flush()
    db_session.add(Comment(poem_id=poem.id, author="User", body="Comment"))
    await db_session.commit()

    await db_session.delete(poem)
    await db_session.commit()

    result = await db_session.execute(select(Comment).where(Comment.poem_id == poem.id))
    assert result.scalars().all() == []

@pytest.mark.asyncio
async def test_poem_uuid_uniqueness(db_session):
    import uuid
    test_uuid = str(uuid.uuid4())
    db_session.add(Poem(uuid=test_uuid, title="First", body="Test", is_draft=False))
    await db_session.commit()

    db_session.add(Poem(uuid=test_uuid, title="Second", body="Test", is_draft=False))
    with pytest.raises(Exception):
        await db_session.commit()

# ─── Environment Variable Tests ───────────────────────────────────────────────

def test_poet_name_from_env():
    assert os.getenv("POET_NAME") == "Test Poet"

def test_database_url_from_env():
    database_url = os.getenv("DATABASE_URL")
    assert database_url is not None
    assert "sqlite" in database_url

# ─── Favorites ────────────────────────────────────────────────────────────────

async def _mk_poems(db_session, n, draft=False):
    poems = [Poem(title=f"p{i}", body="b", is_draft=draft) for i in range(n)]
    db_session.add_all(poems)
    await db_session.commit()
    return [p.id for p in poems]

@pytest.mark.asyncio
async def test_favorites_limit_toggle_and_order(client, db_session, admin_token):
    h = {"Authorization": f"Bearer {admin_token}"}
    ids = await _mk_poems(db_session, 11)
    for i in ids[:10]:
        assert (await client.post(f"/api/poems/{i}/favorite", headers=h)).status_code == 200
    r = await client.post(f"/api/poems/{ids[10]}/favorite", headers=h)
    assert r.status_code == 409 and r.json()["detail"] == "favorites_limit"
    # re-favoriting an existing one is not an error
    assert (await client.post(f"/api/poems/{ids[0]}/favorite", headers=h)).status_code == 200
    # public sees favorites, newest favorite first
    fav = (await client.get("/api/poems?favorites=true&limit=10")).json()["poems"]
    assert len(fav) == 10 and fav[0]["id"] == ids[9] and fav[0]["is_favorite"] is True
    # removing frees a slot
    assert (await client.delete(f"/api/poems/{ids[0]}/favorite", headers=h)).status_code == 200
    assert (await client.post(f"/api/poems/{ids[10]}/favorite", headers=h)).status_code == 200

@pytest.mark.asyncio
async def test_favorites_admin_only_and_no_drafts(client, db_session, admin_token):
    h = {"Authorization": f"Bearer {admin_token}"}
    [pid] = await _mk_poems(db_session, 1)
    [did] = await _mk_poems(db_session, 1, draft=True)
    assert (await client.post(f"/api/poems/{pid}/favorite")).status_code in (401, 403)
    assert (await client.post(f"/api/poems/{did}/favorite", headers=h)).status_code == 400
    await client.post(f"/api/poems/{pid}/favorite", headers=h)
    # turning a favorite into a draft removes it from favorites
    await client.put(f"/api/poems/{pid}", json={"is_draft": 1}, headers=h)
    assert (await client.get("/api/poems?favorites=true", headers=h)).json()["total"] == 0


# ─── Telegram notifications ───────────────────────────────────────────────────

@pytest.fixture
def sent(monkeypatch):
    """Records notify.fire calls instead of calling Telegram."""
    import notify
    monkeypatch.setenv("SITE_URL", "https://s.ru")
    calls = []
    monkeypatch.setattr(notify, "fire", lambda text, photo_path=None: calls.append(text))
    return calls


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_publish_on_create_notifies(client, admin_token, sent):
    r = await client.post("/api/poems", json={"title": "Осень", "body": "b", "is_draft": 0}, headers=_auth(admin_token))
    assert len(sent) == 1
    assert "Осень" in sent[0]
    assert f"https://s.ru/poems/{r.json()['uuid']}" in sent[0]


@pytest.mark.asyncio
async def test_draft_create_is_silent(client, admin_token, sent):
    await client.post("/api/poems", json={"title": "t", "body": "b", "is_draft": 1}, headers=_auth(admin_token))
    assert sent == []


@pytest.mark.asyncio
async def test_draft_turned_published_notifies_once(client, admin_token, sent):
    h = _auth(admin_token)
    pid = (await client.post("/api/poems", json={"title": "t", "body": "b", "is_draft": 1}, headers=h)).json()["id"]
    await client.put(f"/api/poems/{pid}", json={"is_draft": 0}, headers=h)
    assert len(sent) == 1
    await client.put(f"/api/poems/{pid}", json={"body": "new"}, headers=h)
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_edit_published_and_unpublish_are_silent(client, admin_token, sent):
    h = _auth(admin_token)
    pid = (await client.post("/api/poems", json={"title": "t", "body": "b", "is_draft": 0}, headers=h)).json()["id"]
    sent.clear()
    await client.put(f"/api/poems/{pid}", json={"title": "other"}, headers=h)
    await client.put(f"/api/poems/{pid}", json={"is_draft": 1}, headers=h)
    assert sent == []


@pytest.mark.asyncio
async def test_import_is_silent(client, admin_token, sent):
    import io, json, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("poems.json", json.dumps({"poems": [{"uuid": "u-1", "title": "t", "body": "b", "is_draft": 0}]}))
    r = await client.post("/api/poems/import", files={"file": ("p.zip", buf.getvalue(), "application/zip")}, headers=_auth(admin_token))
    assert r.status_code == 200
    assert sent == []


@pytest.mark.asyncio
async def test_comment_notifies(client, db_session, sent):
    poem = Poem(title="Осень", body="b")
    untitled = Poem(title="", body="b")
    db_session.add_all([poem, untitled])
    await db_session.commit()
    await client.post(f"/api/comments/{poem.id}", json={"author": "Аня", "body": "Красиво"})
    assert "Осень" in sent[0] and "Аня" in sent[0] and "Красиво" in sent[0]
    assert f"https://s.ru/poems/{poem.uuid}" in sent[0]
    await client.post(f"/api/comments/{untitled.id}", json={"body": "x"})
    assert "Без названия" in sent[1]


@pytest.mark.asyncio
async def test_comment_survives_telegram_failure(client, db_session, monkeypatch):
    import asyncio
    import types
    import httpx
    import notify
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")

    class Down:  # replaces httpx only inside notify, so the test client keeps working
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *exc): return False
        async def post(self, url, **kwargs): raise httpx.ConnectTimeout("down")

    monkeypatch.setattr(notify, "httpx", types.SimpleNamespace(AsyncClient=Down))
    poem = Poem(title="t", body="b")
    db_session.add(poem)
    await db_session.commit()
    r = await client.post(f"/api/comments/{poem.id}", json={"author": "a", "body": "hi"})
    assert r.status_code == 201
    await asyncio.gather(*list(notify._pending))  # the failing send finished without raising
