# Telegram Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send private-channel Telegram messages (max 1000 characters, with a poem link when possible) on a newly published poem, a new comment, and the end of every AI job.

**Architecture:** One new module `backend/notify.py` (pure formatting helpers plus a fire-and-forget `httpx` sender). Four call sites call `notify.fire(...)`. No table, no migration, no new dependency. A Telegram failure is logged and never reaches the request.

**Tech Stack:** FastAPI, SQLAlchemy async, `httpx` (already in requirements), pytest with `asyncio_mode = auto`.

**Spec:** `docs/superpowers/specs/2026-12-26-telegram-notifications-design.md`

## Global Constraints

- Every message is at most 1000 characters; a cut ends with `…`. The link line is never cut.
- Plain text only: no `parse_mode` (poem text contains `<`, `_`, `*`).
- Env variables: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SITE_URL`. Empty token or chat id means notifications are off (no HTTP call).
- Poem link: `{SITE_URL}/poems/{uuid}` (trailing slash of `SITE_URL` removed). If `SITE_URL` is empty, no link.
- Notify only on: publish (created with `is_draft=false`, or draft turned into published), new comment, AI job end (success and failure). Nothing on edit, restore, apply-fix, delete, favorite, ZIP import, job start.
- No new dependency. No DB change.
- Message text is Russian, like the site.

## Review Focus

- Telegram times out, refuses, or the token is wrong: the comment or poem request still returns its normal response. (Task 1, Task 2)
- Token or chat id empty: no HTTP call is made. (Task 1)
- Poem with `<b>`, `_`, `*` in the text, or a 2000-character title: message is plain text, at most 1000 characters, link still present. (Task 1)
- Editing an already published poem, saving a draft as a draft, unpublishing, and ZIP import send nothing. (Task 2)
- AI job whose poem was deleted meanwhile, or a bootstrap job (`poem_id` is None): no crash, no link. Failed job reports the error. (Task 3)

---

### Task 1: `notify.py` and configuration

**Files:**
- Create: `backend/notify.py`
- Create: `backend/test_notify.py`
- Modify: `.env.example`, `docker-compose.yml` (backend `environment`)

**Interfaces:**
- Produces:
  - `notify.LIMIT = 1000`
  - `notify.poem_url(uuid: str) -> str | None`
  - `notify.compose(text: str, url: str | None, limit: int = LIMIT) -> str` returns `text` cut so that `text + "\n\n" + url` fits in `limit`, with `…` at the cut; without `url` the text alone is cut to `limit`.
  - `async notify.send(text: str, photo_path: str | None = None) -> None` never raises; no-op when off.
  - `notify.fire(text: str, photo_path: str | None = None) -> None` schedules `send` with `asyncio.create_task`, keeps a reference in a module-level set until done.

- [ ] **Step 1: Write the failing tests** in `backend/test_notify.py`:
  - `test_compose_short_text_unchanged`: `compose("hi", "http://x/poems/1") == "hi\n\nhttp://x/poems/1"`.
  - `test_compose_cuts_text_keeps_link`: text of 5000 chars, url of 40 chars → `len(result) <= 1000`, `result.endswith("\n\nhttp://...")`, the part before the link ends with `…`.
  - `test_compose_without_url_cuts_to_limit`: 5000 chars → length exactly 1000, ends with `…`.
  - `test_poem_url_strips_trailing_slash` (monkeypatch `SITE_URL="https://s.ru/"` → `"https://s.ru/poems/abc"`) and `test_poem_url_none_without_site_url`.
  - `test_send_off_without_token`: monkeypatch env token empty, patch `httpx.AsyncClient.post` to a function that fails the test if called; `await notify.send("x")` returns.
  - `test_send_posts_plain_text`: token and chat id set, patched `post` records `(url, kwargs)`; assert url is `https://api.telegram.org/bot<token>/sendMessage`, JSON has `chat_id`, `text`, and no `parse_mode`.
  - `test_send_photo_uses_send_photo`: write a tiny file in `tmp_path`; assert url ends with `/sendPhoto` and caption equals the text.
  - `test_send_swallows_errors`: patched `post` raises `httpx.ConnectTimeout`; `await notify.send("x")` does not raise.

- [ ] **Step 2: Run** `cd backend && pytest test_notify.py -v`. Expected: FAIL (module `notify` missing).

- [ ] **Step 3: Implement** `backend/notify.py` with the interfaces above. Read env on every call (as `ai/config.py` does), so tests can use `monkeypatch`. Use `httpx.AsyncClient(timeout=10)` and `await client.post(...)`; for photos send multipart (`data=` for `chat_id` and `caption`, `files=` for the photo). Log failures with `logging.getLogger("notify").warning(...)`, using the exception type name only (the URL contains the token).

- [ ] **Step 4: Add config.** Append to `.env.example`: `TELEGRAM_BOT_TOKEN=`, `TELEGRAM_CHAT_ID=`, `SITE_URL=` with a one-line comment. Add the same three keys to the backend `environment` in `docker-compose.yml`, each as `${NAME:-}`.

- [ ] **Step 5: Run** `pytest test_notify.py -v`. Expected: all PASS.

- [ ] **Step 6: Commit** `git add backend/notify.py backend/test_notify.py .env.example docker-compose.yml && git commit -m "feat: telegram notify module"`

---

### Task 2: Publish and comment notifications

**Files:**
- Modify: `backend/routers/poems.py` (`create_poem`, `update_poem`), `backend/routers/comments.py` (`add_comment`)
- Test: `backend/test_main.py`

**Interfaces:**
- Consumes: `notify.fire`, `notify.compose`, `notify.poem_url` (Task 1).

- [ ] **Step 1: Write the failing tests** in `test_main.py`. A fixture `sent` monkeypatches `notify.fire` to append `(text, photo_path)` to a list. Tests (use the existing `client` and `admin_token` fixtures):
  - `test_publish_on_create_notifies`: POST a poem with `is_draft=0` → one message containing the poem title and `/poems/<uuid>` when `SITE_URL` is set.
  - `test_draft_create_is_silent`: `is_draft=1` → no message.
  - `test_draft_turned_published_notifies_once`: create draft, PUT `is_draft=0` → one message; a second PUT with a new body → still one.
  - `test_edit_published_and_unpublish_are_silent`: published poem, PUT with a new title; PUT `is_draft=1` → no messages.
  - `test_import_is_silent`: reuse the existing import test's archive → no messages.
  - `test_comment_notifies`: POST a comment → one message with poem title, author and comment text; for an empty poem title the text says `Без названия`.
  - `test_comment_survives_telegram_failure`: leave `notify.fire` unpatched, patch `httpx.AsyncClient.post` to raise; POST a comment → status 201.

- [ ] **Step 2: Run** `pytest test_main.py -k "notif or publish or comment_" -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**
  - `create_poem`: after the commit and refresh, if `not poem.is_draft`, `notify.fire(notify.compose(f"Опубликован новый стих: «{title}»", notify.poem_url(poem.uuid)))`.
  - `update_poem`: read `was_draft = poem.is_draft` before applying `data.is_draft`; after the commit, fire the same message only when `was_draft and not poem.is_draft`.
  - `add_comment`: after the commit, fire `f"Новый комментарий к «{title}» от {author}:\n{body}"` composed with the poem link.
  - `title` is `poem.title or "Без названия"`. Do not touch `import_poems`.

- [ ] **Step 4: Run** the full `pytest -v`. Expected: all PASS (the existing tests stay green).

- [ ] **Step 5: Commit** `git commit -am "feat: notify on publish and new comment"`

---

### Task 3: AI job notifications

**Files:**
- Modify: `backend/notify.py` (add `format_ai`), `backend/ai/jobs.py` (`_run`)
- Test: `backend/test_notify.py` (formatter), `backend/test_ai.py` (hook)

**Interfaces:**
- Consumes: `notify.fire`, `notify.compose`, `notify.poem_url`, `ai.budget.usage_today(db) -> dict` with `spent_usd`, `budget_usd`.
- Produces: `notify.format_ai(kind: str, status: str, result: dict | None, error: str | None, cost_usd: float, title: str | None, spent_usd: float, budget_usd: float) -> str`. First line `AI · <kind> · «<title>»` (no title part when `title` is None). Second line `Стоимость $<cost:.4f>, сегодня $<spent:.2f> из $<budget:.2f>`. Then the body by kind: `fix` → one line per change `before → after (reason)`; `critique` → the three scores, then `strengths`, `weaknesses`, `advice`, `in_context`; `image` → `Картинка готова`; `bootstrap` → `Полный анализ: версия <summary_version>, добавлено стихов <added_poems>`; `status == "failed"` → `Ошибка: <error>`.

- [ ] **Step 1: Write the failing tests.**
  - In `test_notify.py`: `test_format_ai_fix_lists_changes`, `test_format_ai_critique_has_scores_and_advice`, `test_format_ai_failed_shows_error`, `test_format_ai_bootstrap_has_no_poem_title` — assert the exact first two lines and the key phrases above.
  - In `test_ai.py`, following the existing job tests (they replace `jobs.session_factory` and mock the OpenAI client), with `notify.fire` patched to a recorder: `test_done_job_notifies_with_link` (fix job → one message with the change lines and the poem link), `test_image_job_sends_photo` (photo path is `<UPLOADS_DIR>/<image_filename>`), `test_failed_job_notifies_error`, `test_bootstrap_job_has_no_link`, `test_job_with_deleted_poem_does_not_crash` (delete the poem inside the worker; the job still ends `done` or `failed` and no exception escapes `_run`).

- [ ] **Step 2: Run** `pytest test_notify.py test_ai.py -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement** `notify.format_ai` as specified. In `ai/jobs.py` add `async def _announce(db: AsyncSession, job_id: int) -> None`: reload the job, load the poem if `poem_id` is set (title and uuid, or none if deleted), call `usage_today`, build the text with `format_ai`, and `notify.fire(notify.compose(text, notify.poem_url(uuid) if poem else None), photo_path)` where `photo_path` is set only for a done `image` job. Call it at the end of `_run` inside the `async with session_factory()` block, wrapped in `try/except Exception` that logs and swallows, so a notification bug never leaves the task unfinished.

- [ ] **Step 4: Run** the full `pytest -v`. Expected: all PASS.

- [ ] **Step 5: Document.** In `documentation/en` and `documentation/ru`, where the env variables are listed, add the three new variables with one sentence each.

- [ ] **Step 6: Commit** `git commit -am "feat: notify when an AI job ends"`

---

## Self-review notes

- Spec coverage: publish and comment (Task 2), AI success, failure and output (Task 3), 1000-character limit with link (Task 1 `compose`), env and compose (Task 1), no import notification (Task 2 test), bootstrap without link and without summary text (Task 3).
- Open for the builder (from the spec): whether a draft link opens for a non-admin; if not, add `(черновик)` to the message text for draft poems.
