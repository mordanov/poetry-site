# Staging / production split for poetry-site — design

Status: approved by user (2026-12-23). Size: small project, two repos (`poetry-site`, `web-folders`).

## Intent
Separate environments: production = www.levgorev.ru (as today), staging = levgorev.miveralta.ru.
Every PR deploys to staging; every push to `main` deploys to production.

## Goals
- Same image repository (`ghcr.io/mordanov/poetry-backend`) and same Dockerfile for both; only config differs.
- Separate database (`poetry_staging`), role, secrets and uploads volume for staging.
- On first creation, staging DB and uploads are copied from production.

## Non-goals / anti-goals
- No per-PR preview environments: one staging, last PR wins.
- No promotion of the PR image to production: `main` rebuilds the image.
- Staging must never write to production data.

## Approaches
Only one fits: extend the shared `web-folders` stack (one compose, one Postgres cluster, nginx templates driven by `sites.yaml`). A separate compose project would diverge from the shared-VPS infrastructure. Chosen by user: rebuild from `main` (not promote by sha).

## Design

### web-folders
- `docker-compose.yaml`: service `poetry-staging-backend`, image `ghcr.io/mordanov/poetry-backend:${POETRY_STAGING_TAG:-latest}`; env `POETRY_STAGING_*` (DB name/user/password, SECRET_KEY, admin creds, POET_NAME); volume `poetry_staging_uploads_data`; same `recipes-db` cluster.
- `sites.yaml`: entry `poetry-staging` (domain vars, db vars, `health_path: /api/health`, `compose_services: [poetry-staging-backend]`). Existing `deploy-one-db.sh` creates role and DB.
- nginx: http / http-redirect / https templates for `poetry-staging`, upstream `poetry-staging-backend`.
- `scripts/clone-poetry-staging.sh`: idempotent; if `poetry_staging` is empty, `pg_dump poetry | psql poetry_staging` and copy uploads volume; otherwise no-op.
- Manual (user): DNS A record for levgorev.miveralta.ru, certificate via `issue-certificates.sh`, `.env` values on VPS, run clone script.

### poetry-site
- `build-deploy.yml` (push to main): unchanged behaviour; also tag `sha-<commit>`.
- New `staging.yml` on `pull_request` (same-repo PRs only, secrets unavailable to forks): build and push `sha-<commit>`, SSH, set `POETRY_STAGING_TAG`, `docker compose up -d --no-deps poetry-staging-backend`, check `/api/health`. Runs parallel to tests.
- `concurrency` group per staging so deploys serialize.

## Risks / left to builder
- Staging holds a copy of production data (comments). Check outbound integrations (e.g. Leonardo webhook in `backend/routers`) so staging does not call or get called as production.
- Agent cannot SSH to the VPS; server-side steps are documented for the user.
- Exact nginx template names and `sites-lib.sh` conventions to be confirmed while planning.
