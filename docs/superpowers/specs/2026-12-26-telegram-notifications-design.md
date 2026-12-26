# Telegram notifications: design

## Intent
The site owner is not the poet. They want a private Telegram channel that tells them what happens on the site: new published poems, new comments, and AI calls (cost and the text the model returned), each with a link to the poem.

## Goals
- Message on a newly published poem (created with `is_draft=false`, or a draft turned into a published poem).
- Message on every new comment (title of the poem, author, comment text).
- Message when an AI job ends, success or failure: kind, poem title, cost of the call, spent today vs `AI_DAILY_BUDGET_USD`, and the model output as shown in the admin form.
- Link `SITE_URL/poems/{uuid}` in every message that has a poem.

## Non-goals
- No messages for edits, restored versions, applied fixes, deletes, favorites.
- No message when a job starts (cost is known only at the end).
- No guaranteed delivery, no retries, no outbox table.
- No message per poem on ZIP import (it would flood the channel).

## Anti-goals
- A Telegram failure or a missing token must never fail or slow a site request.

## Constraints
- Private channel, so drafts and critiques may be sent as they are.
- Telegram text limit is 4096; we cut every message to 1000 characters, ending with `…`. A photo caption is cut the same way (Telegram limit 1024).
- No new table, no migration, no new dependency (`httpx` is already installed).

## Approaches
- **A. Direct calls to a small `notify.py` (chosen).** Fire-and-forget asyncio task using `httpx` and the Bot API. Trade-off: a message is lost if Telegram is down or the backend restarts during the send.
- **B. Outbox table plus sender loop.** Reliable, but needs a table, a migration and a loop. Too much for a personal channel. A can grow into B later.
- **C. Separate bot service polling the DB.** Extra container for four events. Rejected.

## Design (owner-decided parts)
- `backend/notify.py`: `send(text, photo_path=None)`. Settings from env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SITE_URL`. If the token or chat id is empty, notifications are off.
- Call sites: `create_poem` and `update_poem` in `routers/poems.py` (publish transition only), `add_comment` in `routers/comments.py`, end of `_run` in `ai/jobs.py`.
- AI messages: fix = the `changes` list (before → after, reason); critique = three scores, strengths, weaknesses, advice, `in_context`; image = the image as a photo; bootstrap = summary version and number of added poems, no link; failure = the error text and the estimated cost.
- Errors are logged, never raised.

## My calls (not discussed, please check)
- Skip notifications on ZIP import.
- Skip notifications for bootstrap summary text (the 1000-character cut makes it useless; only version and count).
- Add the three variables to `.env.example` and `docker-compose.yml`.
- Tests with the HTTP call mocked: publish transition detection, comment, AI success and failure, cut to 1000, notifications off without a token.

## Left to the builder
- Exact message wording and layout, with Russian text as on the site.
- Whether the draft link opens for a non-admin visitor (check the frontend); if not, mark such links as "draft".
- Where the "spent today" value comes from (`ai/budget.py: usage_today`).
