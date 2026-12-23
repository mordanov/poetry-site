# Staging / production split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PRs deploy poetry-site to levgorev.miveralta.ru (staging); pushes to `main` deploy to www.levgorev.ru (production) as today.

**Architecture:** Extend the shared `web-folders` stack with a second backend service on the same image repo, its own DB in the shared Postgres, its own uploads volume, and its own nginx site rendered from `sites.yaml`. `poetry-site` CI gets a PR workflow that pushes `sha-<commit>` and rolls only the staging service.

**Tech Stack:** Docker Compose, nginx templates (envsubst via `nginx/start.sh`), PostgreSQL (shared `recipes-db`), GitHub Actions, bash.

**Spec:** `poetry-site/docs/superpowers/specs/2026-12-23-staging-production-design.md`

Repos: `W` = `/Users/aleksandr/Local/web-projects/web-folders`, `P` = `/Users/aleksandr/Local/web-projects/poetry-site`.

## Global Constraints
- Image repo stays `ghcr.io/mordanov/poetry-backend`; staging tag via `POETRY_STAGING_TAG` (default `latest`).
- Staging domain `levgorev.miveralta.ru`; env vars prefixed `POETRY_STAGING_`.
- Staging DB name `poetry_staging`; volume `poetry_staging_uploads_data`.
- Production service `poetry-backend` and its data must not be modified or restarted by staging steps (`--no-deps`, never `down -v`).
- Clone script is idempotent: never overwrites a non-empty staging DB.
- Agent cannot SSH to the VPS; server steps go in Task 5 as a runbook for the user.

## Review Focus
- Clone script run twice: second run is a no-op and leaves staging data intact.
- Clone script run when production DB is unreachable or `poetry_staging` missing: exits non-zero, no partial state reported as success.
- PR from a fork: staging workflow does not run (no secrets).
- Two PRs pushed quickly: deploys serialize, last one wins, no concurrent `compose up`.
- Staging health failing after deploy: workflow fails (not green).

---

### Task 1: Staging backend service in web-folders compose

**Files:**
- Modify: `W/docker-compose.yaml` (service next to `poetry-backend` ~line 187; `volumes:` block ~line 1323; nginx `depends_on` ~line 329; nginx `environment` ~line 269; the two `POETRY_POSTGRES_*` env blocks for `recipes-db` at lines ~12 and ~84 are for DB init — add the `POETRY_STAGING_POSTGRES_*` trio only where `POETRY_POSTGRES_*` appears if the file's pattern requires it)
- Modify: `W/.env.example` (if present; else document in README)

**Interfaces:**
- Produces: service `poetry-staging-backend`, volume `poetry_staging_uploads_data`, env vars `POETRY_STAGING_POSTGRES_DB|USER|PASSWORD`, `POETRY_STAGING_SECRET_KEY`, `POETRY_STAGING_ADMIN_USERNAME|PASSWORD`, `POETRY_STAGING_POET_NAME`, `POETRY_STAGING_TAG`, `POETRY_STAGING_PRIMARY_DOMAIN`, `POETRY_STAGING_SERVER_NAMES`.

- [ ] **Step 1:** Add `poetry-staging-backend`: copy of `poetry-backend` with image `ghcr.io/mordanov/poetry-backend:${POETRY_STAGING_TAG:-latest}`, `DATABASE_URL` pointing at `recipes-db` / `${POETRY_STAGING_POSTGRES_DB:-poetry_staging}` with staging user/password, staging SECRET_KEY/admin/POET_NAME vars, volume `poetry_staging_uploads_data:/app/data/uploads`, same `expose`/`depends_on`/`restart`.
- [ ] **Step 2:** Declare the volume; add `POETRY_STAGING_PRIMARY_DOMAIN`/`POETRY_STAGING_SERVER_NAMES` to the nginx service environment and `poetry-staging-backend` to its `depends_on`, mirroring how `poetry-backend` and `POETRY_*` domain vars are wired. Check the `recipes-db` init env blocks: add the staging DB trio wherever the `POETRY_POSTGRES_*` trio is passed.
- [ ] **Step 3:** Verify: `cd W && POETRY_STAGING_TAG=latest docker compose -f docker-compose.yaml config -q` exits 0 and `docker compose config --services | grep poetry-staging-backend` prints the service.
- [ ] **Step 4: Commit** in `W`: `feat(poetry): add staging backend service`.

### Task 2: Staging site in sites.yaml and nginx templates

**Files:**
- Modify: `W/sites.yaml` (after the `poetry` entry, line ~54)
- Create: `W/nginx/templates/poetry-staging-http.conf.template`, `poetry-staging-http-redirect.conf.template`, `poetry-staging-https.conf.template`

**Interfaces:**
- Consumes: env vars and service name from Task 1.
- Produces: site id `poetry-staging` rendered by `nginx/start.sh` from `<id>-*.conf.template`.

- [ ] **Step 1:** Add `sites.yaml` entry: `id: poetry-staging`, `priority: 21`, `cert_label: poetry-staging`, `domain.primary_var: POETRY_STAGING_PRIMARY_DOMAIN`, `server_names_var: POETRY_STAGING_SERVER_NAMES`, `db` vars `POETRY_STAGING_POSTGRES_DB|USER|PASSWORD`, `health_path: /api/health`, `compose_services: [poetry-staging-backend]`.
- [ ] **Step 2:** Create the three templates as copies of the `poetry-*` ones with `POETRY_` → `POETRY_STAGING_` in `${...}` vars, `poetry-backend` → `poetry-staging-backend`, `$poetry_backend` → `$poetry_staging_backend`; keep `root /srv/poetry-site` (same frontend files). Add `add_header X-Robots-Tag "noindex" always;` to http and https servers so staging is not indexed.
- [ ] **Step 3:** Verify rendering: run the repo's existing site-rendering check if one exists (`ls W/tests`, `W/scripts`); otherwise render with `envsubst` using dummy vars and run `nginx -t` in `docker run --rm -v ... nginx:alpine` (backend host unresolved is fine because `set $var` defers resolution). Expected: `syntax is ok`.
- [ ] **Step 4: Commit** in `W`: `feat(poetry): add staging nginx site`.

### Task 3: Idempotent clone script

**Files:**
- Create: `W/scripts/clone-poetry-staging.sh` (executable, `set -euo pipefail`)
- Test: `W/tests/clone-poetry-staging.test.sh` (plain bash assertions using a stubbed `compose`/`docker`, matching style of existing tests if any)

**Interfaces:**
- Consumes: `.env` vars from Task 1, existing `deploy-one-db.sh` having created role/DB `poetry_staging`.
- Produces: `clone-poetry-staging.sh` exit 0 if cloned or already populated; non-zero on any failure.

- [ ] **Step 1: Test first.** Cases: (a) staging DB has rows in `poems` → script prints `already populated, skipping` and does not call `pg_dump`; (b) staging empty → calls dump/restore and uploads copy once; (c) prod dump fails → exit non-zero.
- [ ] **Step 2:** Run test, expect FAIL (script missing).
- [ ] **Step 3:** Implement: source `.env` as `deploy-one-db.sh` does; emptiness check = `SELECT count(*) FROM information_schema.tables WHERE table_schema='public'` on `poetry_staging` equals 0. Copy: `docker compose exec -T recipes-db pg_dump -U <admin> -d <POETRY_POSTGRES_DB> --no-owner --no-acl | psql ... -d <POETRY_STAGING_POSTGRES_DB>` then `ALTER ... OWNER` handled by `--no-owner` + restoring as staging user. Uploads: `docker run --rm -v poetry_uploads_data:/from:ro -v poetry_staging_uploads_data:/to alpine cp -a /from/. /to/` (use the real compose-prefixed volume names via `docker volume ls`/`docker compose config`). Stop `poetry-staging-backend` before copy, start after.
- [ ] **Step 4:** Run test, expect PASS.
- [ ] **Step 5: Commit** in `W`: `feat(poetry): staging clone script`.

### Task 4: poetry-site CI

**Files:**
- Modify: `P/.github/workflows/build-deploy.yml` (add tag `ghcr.io/mordanov/poetry-backend:sha-${{ github.sha }}` next to `:latest`)
- Create: `P/.github/workflows/staging.yml`
- Modify: `P/README.md` and `P/documentation/{en,ru}` only where deployment is described

**Interfaces:**
- Consumes: service `poetry-staging-backend` and var `POETRY_STAGING_TAG` (Task 1), existing secrets `VPS_SSH_KEY`, `VPS_HOST`, `VPS_USER`.

- [ ] **Step 1:** `staging.yml`: `on: pull_request` (types opened, synchronize, reopened); `if: github.event.pull_request.head.repo.full_name == github.repository`; `permissions: contents: read, packages: write`; `concurrency: {group: staging-deploy, cancel-in-progress: true}`.
- [ ] **Step 2:** Jobs `build` (login to ghcr, build-push `./backend` with tag `sha-${{ github.event.pull_request.head.sha }}`) and `deploy` (needs build): SSH as in `build-deploy.yml`, then on VPS: `cd /home/deploy/web-folders && sed/ grep-replace POETRY_STAGING_TAG=<tag> in .env (append if absent) && docker compose pull poetry-staging-backend && docker compose up -d --no-deps poetry-staging-backend`.
- [ ] **Step 3:** Health gate: after up, loop up to 60s on `curl -fsS https://levgorev.miveralta.ru/api/health`; fail workflow if it never succeeds.
- [ ] **Step 4:** Verify YAML: `actionlint P/.github/workflows/*.yml` (or `python -c "import yaml,sys;yaml.safe_load(open(...))"` if actionlint absent). Expected: no errors.
- [ ] **Step 5: Commit** in `P`: `ci: deploy PRs to staging` (include the spec and this plan).

### Task 5: Server runbook (user executes; agent cannot SSH)

**Files:**
- Create: `W/docs/poetry-staging.md` (or section in `W/README.md`)

- [ ] **Step 1:** Document in order: (1) DNS A record `levgorev.miveralta.ru` → VPS; (2) add `POETRY_STAGING_*` values to `/home/deploy/web-folders/.env` (distinct SECRET_KEY, admin password, DB password); (3) `./issue-certificates.sh` for the new domain; (4) `./deploy-one-db.sh` to create role/DB and render nginx; (5) `scripts/clone-poetry-staging.sh`; (6) open a test PR and check `https://levgorev.miveralta.ru/api/health`; (7) rollback: set `POETRY_STAGING_TAG=latest`, `docker compose up -d --no-deps poetry-staging-backend`.
- [ ] **Step 2:** Verify: every command named exists in `W` (`ls`), no step touches `poetry-backend`.
- [ ] **Step 3: Commit** in `W`: `docs(poetry): staging runbook`.

---
Self-review: spec coverage — compose (T1), sites/nginx (T2), clone of DB+uploads (T3), CI main tag + PR workflow (T4), manual DNS/cert/env (T5). Names consistent across tasks. Leonardo webhook is inbound only (`backend/routers/webhooks.py`), so staging makes no outbound prod calls; only risk is an external config pointing at staging, none planned.
