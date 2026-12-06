# DeadlineX — Production Readiness & Security Audit (`P3-02`)

**Audited Repository:** `ankeshbit/DeadlineX` (`main` branch, base commit `b2443875a0664eff364b7049cb655ef486c82768`)  
**Audit Method:** Direct code inspection of backend modules, Alembic migrations, ingestion pipeline, Celery workers, React frontend, Dockerfile, Docker Compose, `.github/workflows/ci.yml`, and architectural decisions (`docs/DECISIONS.md`).  
**Scope Note:** Every finding below is grounded in observed code paths or verifiable runtime checks. Phase 4 roadmap features (`P4-01` moderation/reports UI/API, `P4-02` admin audit/analytics UI/API, `P4-03` data export `GET /v1/me/export`) are explicitly distinguished as deferred per `docs/IMPLEMENTATION_PLAN.md`.

---

## Executive Summary

DeadlineX already enforces several strong foundational controls:
- **Authentication & Authorization:** Firebase Admin SDK verification with `check_revoked=True`, per-request token verification caching, explicit Postgres role resolution (`users.role`), and an automated router scanner (`tests/test_router_security.py`) verifying every route declares `get_current_user`, `get_optional_current_user`, `require_verified`, `require_admin`, `require_firebase_claims`, or `allow_public`.
- **SQL & Schema Safety:** SQLAlchemy 2.0 parameterized queries throughout, `pg_insert(...).on_conflict_do_nothing`, `FOR UPDATE SKIP LOCKED` worker claims, and active-only partial unique indexes.
- **No Secret Leaks in Git History:** Scanned Git history (`git log --all --name-only`); only `.env.example` is tracked, with `.env` excluded by `.gitignore`.

The audit identified **4 High**, **6 Medium**, and **3 Low** concrete gaps that should be addressed or explicitly mitigated before a controlled student beta launch.

---

## Findings Register (Prioritized High to Low)

### HIGH-01 — `SafeFetcher` lacks connect-time IP pinning and inherits proxy environment variables
- **Severity:** High
- **Affected Component:** `backend/app/ingestion/fetcher.py` (`SafeFetcher._build_client`, `_single_get_with_redirects`)
- **Description:** `SafeFetcher` validates DNS resolution in `validate_public_http_url()` before calling `httpx.Client.stream()`, then lets OS/socket connect resolve the hostname again. It also uses `httpx.Client(...)` defaults (`trust_env=True`), which would honor `HTTP_PROXY`/`HTTPS_PROXY` environment variables if injected into the worker runtime.
- **Evidence:** `backend/app/ingestion/fetcher.py:251-262` constructs `httpx.Client(timeout=timeout, follow_redirects=False, transport=self.transport, ...)` without `trust_env=False` or a connect-time pinned `httpcore.NetworkBackend`.
- **Potential Impact:** A fast-TTL DNS rebinding attack could flip an A/AAAA record to a loopback/metadata IP between pre-validation and socket connect, or an ambient proxy env var could bypass local SSRF checks.
- **Recommended Remediation:**
  1. Set `trust_env=False` on `httpx.Client` inside `SafeFetcher._build_client()`.
  2. Implement a custom `httpcore.SyncBackend` (`_SSRFPinnedNetworkBackend`) on the default `httpx.HTTPTransport` pool so `connect_tcp()` resolves once via `self.resolver or default_dns_resolver`, validates every returned IP via `is_public_ip()`, and connects directly to the validated IP literal while preserving original `server_hostname` SNI and `Host` headers.
  3. **Remaining Residual Risk (Honest Assessment):** Application-level connect-time pinning closes the Python client DNS-rebinding TOCTOU window, but does **not** replace host/network-level egress firewalling if other OS binaries or future external fetchers are introduced; production worker containers should still enforce network egress rules + `INGESTION_ALLOWED_DOMAINS`.
- **Status:** Fixed in `P3-02`.

### HIGH-02 — Missing production startup fail-closed config validation & silent email fallback
- **Severity:** High
- **Affected Component:** `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/core/security.py`, `backend/app/modules/notifications/email_provider.py`
- **Description:** `create_app()` and `Settings` allow `app_env="production"` (or `"staging"`) to boot with unsafe local defaults:
  1. `cursor_signing_secret == "replace-with-local-dev-cursor-secret"`
  2. `cors_origins` containing `"*"` alongside `allow_credentials=True` in `CORSMiddleware`
  3. `firebase_auth_emulator_host` still set (which causes `firebase_admin` to skip signature verification against real Google keys!)
  4. `firebase_project_id == "deadlinex-local"` without real Firebase credentials
  5. `get_email_provider()` (`email_provider.py:173-176`) silently downgrades `email_provider="resend"` to `ConsoleEmailProvider()` if `RESEND_API_KEY` is missing.
- **Evidence:** `backend/app/core/config.py:48-63`, `backend/app/main.py:61-67`, `backend/app/core/security.py:59-60`, `backend/app/modules/notifications/email_provider.py:171-187`.
- **Potential Impact:** Forged keyset cursors, broken/over-permissive cross-origin credential exposure, bypassed Firebase token verification if emulator host leaks into prod env, or silently dropped student reminder emails.
- **Recommended Remediation:** Add explicit `validate_runtime_settings(settings)` enforced on non-test/non-local startup (`app_env in {"staging", "production"}`) rejecting weak dev secrets, emulator host in staging/prod, wildcard CORS with credentials, and missing `RESEND_API_KEY` when `email_provider == "resend"` (raising `RuntimeError` rather than falling back to `ConsoleEmailProvider`).
- **Status:** Fixed in `P3-02`.

### HIGH-03 — Incomplete Redis rate limiting across abuse-prone endpoints and missing `Retry-After` header
- **Severity:** High
- **Affected Component:** `backend/app/core/rate_limit.py`, `backend/app/core/errors.py`, `backend/app/modules/{auth,opportunities,catalog,reminders,sources}/router.py`
- **Description:** Only `POST /v1/me/matches/refresh` and internal outbound email delivery invoked `enforce_rate_limit()`. Auth synchronization (`POST /v1/auth/sync`), opportunity discovery/search (`GET /v1/opportunities`), skills typeahead (`GET /v1/skills`), reminder creation/reconciliation/cancellation (`POST/PATCH /v1/me/reminders*`), and admin manual source runs (`POST /v1/admin/sources/{id}/run`) lacked endpoint rate limiting. Furthermore:
  - `rate_limit.py` hardcoded `"Too many refresh requests..."` regardless of caller scope.
  - 429 responses placed `retry_after_seconds` in JSON details only and omitted the standard HTTP `Retry-After` header.
  - `INCR` + separate `EXPIRE` could leave keys without a TTL if interrupted mid-call, and every check created a fresh `Redis.from_url(...)` connection.
- **Evidence:** Search across `backend/app` for `enforce_rate_limit` returned only `matching/service.py:333` and `notifications/service.py:243`; `backend/app/core/rate_limit.py:61-75`; `backend/app/core/errors.py:79-82,104-106`.
- **Potential Impact:** Automated scraping/enumeration of feed/skills, brute-force `/v1/auth/sync` pressure on DB/Firebase, spam reminder creation/reconciliation, and repeated triggered external ingestion fetches.
- **Recommended Remediation:** Upgrade `enforce_rate_limit()` to use an atomic Redis Lua `INCR`+`EXPIRE` script with cached Redis connection pooling and scope-specific error messages, emit HTTP `Retry-After` on `RateLimitedError` responses, add env-configurable per-category rate limits (`RATE_LIMIT_*`), and apply them across auth sync, discovery/search, reminders mutations, admin source runs, and account deletion while keeping limits generous enough for normal browsing.
- **Status:** Fixed in `P3-02`.

### HIGH-04 — Immediate hard account deletion (`DELETE /v1/me` per `DEC-007`) not yet implemented
- **Severity:** High
- **Affected Component:** `backend/app/modules/users/router.py`, `backend/app/modules/users/service.py`, `backend/app/modules/users/schemas.py`
- **Description:** `docs/DECISIONS.md` (`DEC-007`) defines immediate hard account deletion (`DELETE /v1/me`), requiring `check_revoked=True`, `{"confirm": "DELETE"}`, Firebase refresh-token revocation + account deletion, PII-free `audit_logs` insertion, and full cascading deletion of PostgreSQL user data. Currently `users/router.py` exposes only `GET /v1/me`.
- **Evidence:** `backend/app/modules/users/router.py:1-23`.
- **Potential Impact:** Students in a real-user beta cannot exercise account erasure / DPDP Act 2023 deletion rights, and partial failure / retry guarantees around Firebase + PostgreSQL erasure remain untested.
- **Recommended Remediation:** Implement `DELETE /v1/me` (returning `204 No Content`) requiring `get_current_user` (`check_revoked=True`), `{"confirm": "DELETE"}`, rate-limiting, transactionally staging the PII-free `account_deleted` `audit_logs` entry and deleting `users`, then revoking tokens and calling Firebase `delete_user` (treating `UserNotFoundError` as idempotent success) **before** committing PostgreSQL so transient Firebase failures roll back cleanly without falsely reporting `204` or locking the user out of retries. Keep `GET /v1/me/export` cleanly scoped to `P4-03` or documented.
- **Status:** Fixed in `P3-02` (`DELETE /v1/me` implemented & tested; `GET /v1/me/export` remains tracked under `P4-03`).

---

### MEDIUM-01 — Missing HTTP security response headers, request body size guard, and `X-Request-ID` / `User-Agent` sanitization
- **Severity:** Medium
- **Affected Component:** `backend/app/main.py`, `backend/app/modules/{admin,sources}/router.py`
- **Description:**
  1. API responses do not include baseline security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Cache-Control: no-store` on `/v1/auth/*` and `/v1/me*`, and `Strict-Transport-Security` in staging/production).
  2. `request_context_middleware` accepts arbitrary `X-Request-ID` headers without character/length validation (enabling header/log pollution).
  3. No middleware rejects oversized JSON request bodies before parsing.
  4. `_request_metadata` persists raw untruncated `User-Agent` strings into `audit_logs`.
- **Evidence:** `backend/app/main.py:69-92`, `backend/app/modules/admin/router.py:28-37`, `backend/app/modules/sources/router.py:55-64`.
- **Potential Impact:** Clickjacking/MIME-sniffing risk on API responses, oversized payload memory pressure, and noisy/injected audit metadata or correlation headers.
- **Recommended Remediation:** Add security headers middleware, validate `X-Request-ID` (`^[A-Za-z0-9._-]{1,64}$`), cap incoming request `Content-Length` / body size (default `1 MiB`), and truncate/sanitize stored `User-Agent` headers.
- **Status:** Fixed in `P3-02`.

### MEDIUM-02 — Unbounded `max_items` / `config` bounds and raw `javascript:` scheme preservation in ingestion connectors
- **Severity:** Medium
- **Affected Component:** `backend/app/ingestion/connectors/{api,html}.py`, `backend/app/ingestion/normalizer.py`, `backend/app/modules/sources/schemas.py`
- **Description:** Unlike `RssConnector` (which constrains `max_items` to `1..200`), `JsonApiConnector` and `HtmlSelectorConnector` call `int(config.get("max_items", ...))` without validating type/bounds in `validate_config()`, and `SourceCreateIn`/`SourceUpdateIn` accept arbitrary depth/key counts in `config` dicts. Additionally, `_select_href()` / `urljoin()` on RSS/API/HTML items preserves non-HTTP schemes like `javascript:...` inside raw extraction snapshots (even though `validate_candidate()` blocks promoting them).
- **Evidence:** `backend/app/ingestion/connectors/api.py:56-73,96`, `backend/app/ingestion/connectors/html.py:24-56,74`, `backend/app/modules/sources/schemas.py:39,90`.
- **Potential Impact:** Misconfigured admin source can trigger `ValueError`/`TypeError` during parsing or iterate over huge feed arrays; defense-in-depth scheme sanitization reduces stored risky URL payloads.
- **Recommended Remediation:** Validate `1 <= max_items <= 200` consistently across all connectors, validate bounded JSON size/depth in `SourceCreateIn`/`SourceUpdateIn`, and discard non-HTTP(S) schemes when resolving connector links.
- **Status:** Fixed in `P3-02`.

### MEDIUM-03 — Unbounded historical query in `sources/repository.py` (`get_latest_runs_for_sources`)
- **Severity:** Medium
- **Affected Component:** `backend/app/modules/sources/repository.py:67-82`
- **Description:** `get_latest_runs_for_sources()` fetches **every** historical `OpportunitySourceRun` matching `source_ids` and deduplicates in Python rather than selecting the latest run per source in SQL.
- **Evidence:** `backend/app/modules/sources/repository.py:73-82`.
- **Potential Impact:** Linear memory and query-time degradation on `GET /v1/admin/sources` as automated Beat polling accumulates run rows over weeks.
- **Recommended Remediation:** Use SQLAlchemy `.distinct(OpportunitySourceRun.source_id)` (`SELECT DISTINCT ON (source_id) ... ORDER BY source_id, started_at DESC`) so PostgreSQL returns at most one row per source.
- **Status:** Fixed in `P3-02`.

### MEDIUM-04 — Production Docker image runs as `root` with `--reload` enabled
- **Severity:** Medium
- **Affected Component:** `backend/Dockerfile`, `docker-compose.yml`
- **Description:** `backend/Dockerfile:16` ends with `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]` and runs as `root` (UID 0).
- **Evidence:** `backend/Dockerfile:1-16`.
- **Potential Impact:** Running as `root` violates least privilege; shipping `--reload` in the default container image increases memory/CPU overhead and file-watcher failure risk in production deployments.
- **Recommended Remediation:** Create a non-root user (`appuser`) in `backend/Dockerfile`, drop privileges via `USER appuser`, remove `--reload` from the image `CMD`, and keep `--reload` explicitly on the local development `backend` service `command` in `docker-compose.yml`. Also document Render/Vercel/Neon/Redis production separation clearly.
- **Status:** Fixed in `P3-02`.

### MEDIUM-05 — Frontend lacks React `ErrorBoundary`, explicit `rel="noopener noreferrer"` on two links, and `http(s)` URL guard
- **Severity:** Medium
- **Affected Component:** `frontend/src/App.tsx`, `frontend/src/pages/{AdminIngestionPage,CalendarPage,OpportunityDetailPage,ApplicationDetailPage,TrackerPage}.tsx`, `frontend/src/lib/apiClient.ts`
- **Description:**
  1. `App.tsx` has no React `ErrorBoundary`, so an unexpected runtime component error yields a blank white screen.
  2. `AdminIngestionPage.tsx:441` and `CalendarPage.tsx:408` render `<a href={...} target="_blank" rel="noreferrer">` without explicit `noopener` and without a frontend URL-scheme guard (`toSafeExternalUrl`).
  3. `ApiError` does not preserve `retryAfterSeconds` cleanly from rate-limited (`429`) payloads for consistent UX messaging.
- **Evidence:** `frontend/src/App.tsx:94-104`, `frontend/src/pages/AdminIngestionPage.tsx:439-447`, `frontend/src/pages/CalendarPage.tsx:406-414`.
- **Potential Impact:** Poor fault isolation on component render crashes, inconsistent external link hardening, and generic error text on `429` throttling.
- **Recommended Remediation:** Add a top-level `ErrorBoundary` component with recovery controls, add a shared `toSafeExternalUrl()` helper blocking `javascript:`/`data:` URIs across external `<a>` tags with `rel="noopener noreferrer nofollow ugc"`, and expose friendly `429` retry timing / `403`/`5xx` messages in `ApiClient`.
- **Status:** Fixed in `P3-02`.

### MEDIUM-06 — CI workflow lacks `docker compose config` validation
- **Severity:** Medium
- **Affected Component:** `.github/workflows/ci.yml`
- **Description:** CI runs backend lint/typecheck/alembic/pytest and frontend lint/typecheck/test/build, but does not validate `docker-compose.yml` or Dockerfile syntax.
- **Evidence:** `.github/workflows/ci.yml:1-108`.
- **Potential Impact:** Broken Compose YAML or service dependency syntax could merge unnoticed.
- **Recommended Remediation:** Add a lightweight `docker` validation job running `docker compose config -q` in `.github/workflows/ci.yml`.
- **Status:** Fixed in `P3-02`.

---

### LOW-01 — Transitive `@grpc/grpc-js` High advisory in Firebase JS SDK (`npm audit`)
- **Severity:** Low (False-positive in current usage / Deferred upstream)
- **Affected Component:** `frontend/package.json` (`firebase@^13.4.0` -> transitive `@firebase/firestore` -> `@grpc/grpc-js`)
- **Description:** `npm audit --omit=dev` flags 4 indirect high advisories on `@grpc/grpc-js <= 1.13.5` pulled in by `@firebase/firestore`. DeadlineX does **not** initialize or import Firestore anywhere (`frontend/src/lib/firebase.ts` uses Auth only), and `npm audit fix --force` proposes a breaking downgrade to `firebase@9.14.0`.
- **Potential Impact:** None in current auth-only build (`@firebase/firestore` is tree-shaken out of the production Vite bundle).
- **Recommended Remediation:** Keep `firebase@^13.4.0` for now and monitor upstream Firebase SDK releases removing vulnerable `@grpc/grpc-js` ranges.
- **Status:** Deferred (documented).

### LOW-02 — `events` / analytics & student listing reports (`P4-01`, `P4-02`, `P4-03` export) not yet exposed
- **Severity:** Low (Scheduled Phase 4 scope)
- **Affected Component:** `opportunity_reports`, `audit_logs` read APIs, `GET /v1/me/export`
- **Description:** Database tables (`opportunity_reports`, `audit_logs`, `events`) and backend visibility/threshold predicates (`_open_scam_report_exists`) are implemented, while user-facing report submission (`POST /v1/opportunities/{id}/report`), admin moderation/audit UIs (`P4-01`/`P4-02`), and JSON data export (`P4-03`) are not yet built.
- **Potential Impact:** Controlled alpha users must flag bad listings via founder/admin channels until `P4-01` ships, and self-service JSON export awaits `P4-03`.
- **Recommended Remediation:** Complete in Phase 4 (`P4-01`, `P4-02`, `P4-03`) prior to open public launch; acceptable for closed college beta.
- **Status:** Deferred (Phase 4 roadmap).

### LOW-03 — Non-HTTP port restriction during ingestion
- **Severity:** Low
- **Affected Component:** `backend/app/ingestion/fetcher.py` (`validate_public_http_url`)
- **Description:** `validate_public_http_url` permits HTTP(S) schemes on arbitrary numeric ports (e.g., `:25` or `:6379` on an external host) instead of restricting to standard web ports (`80`, `443`, `8080`, `8443`).
- **Evidence:** `backend/app/ingestion/fetcher.py:157-160`.
- **Potential Impact:** Minimal with `allowed_domains` and admin-only source creation, though restricting ports further narrows outbound scan abuse surface.
- **Recommended Remediation:** Restrict ingestion URLs to standard web ports (`{80, 443, 8080, 8443}`) unless explicitly configured otherwise.
- **Status:** Fixed in `P3-02` (default allowed ports `{80, 443, 8080, 8443}`).
