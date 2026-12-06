# Controlled Beta Load Test Report

**Date:** 2026-12-06  
**Target Environment:** Local Docker Compose stack (`deadlinex-backend`, `deadlinex-postgres`, `deadlinex-redis`, `deadlinex-firebase-emulator`, `deadlinex-worker`, `deadlinex-beat`)  
**Tooling:** `k6` (`C:\Program Files\k6\k6.exe`) + `scripts/load/seed_load_data.py` + `scripts/load/beta_load_test.js`

---

## 1. Benchmark Scope & Environment Constraints

> [!NOTE]
> These metrics reflect a **controlled local Docker Compose benchmark** (single `uvicorn` backend process, local PostgreSQL 16, local Redis 7, and Firebase Auth Emulator on Windows), **not** live production Neon or cloud host throughput. Production capacity on hosted tiers must be measured separately against staging if required.

- **Seeded synthetic dataset (cleaned up immediately after run):**
  - `100` verified synthetic opportunities across categories and work modes
  - `25` onboarded student accounts in Firebase Auth Emulator + PostgreSQL (each with saved bookmarks and a tracked application)
  - `1` disposable admin account (`POST /v1/admin/analytics/overview` verification)
- **Workload configuration (`scripts/load/beta_load_test.js`):**
  - Scenario: `constant-vus`, **25 virtual users** for **30s** (`1.5s` think-time per iteration, staying below per-user `120 req/60s` discovery rate limits)
  - Thresholds enforced: `http_5xx_errors: count == 0`, `http_req_duration: p(95) < 750ms`

---

## 2. Observed Results

| Metric | Observed Value |
| :--- | :--- |
| Total requests (`http_reqs`) | `1,762` (`54.65 req/s`) |
| Complete iterations | `214` (`6.64 iter/s`, `0` interrupted) |
| Checks passed (`checks_succeeded`) | `100.00%` (`1,762 / 1,762`) |
| HTTP failures (`http_req_failed`) | `0.00%` (`0 / 1,762`) |
| HTTP 5xx errors (`http_5xx_errors`) | `0` |
| Latency `min` | `2.44 ms` |
| Latency `med` (**p50**) | `248.44 ms` |
| Latency `avg` | `264.17 ms` |
| Latency `p(90)` | `513.44 ms` |
| Latency `p(95)` | `584.72 ms` (threshold `< 750 ms` **PASSED**) |
| Latency `p(99)` | `747.70 ms` |
| Latency `max` | `1,150.00 ms` (`1.15s`) |

### Per-Endpoint Check Breakdown

| Endpoint | Checks Passed | Failures |
| :--- | :---: | :---: |
| `GET /healthz` | `214` | `0` |
| `GET /readyz` | `214` | `0` |
| `GET /v1/opportunities?limit=20` | `214` | `0` |
| `GET /v1/opportunities?q=...&work_mode=remote` | `214` | `0` |
| `GET /v1/opportunities/{id}` | `214` | `0` |
| `GET /v1/me/profile` | `214` | `0` |
| `GET /v1/me/saved-opportunities` | `214` | `0` |
| `GET /v1/me/applications` | `214` | `0` |
| `GET /v1/admin/analytics/overview` | `50` | `0` |

---

## 3. Bottlenecks & Tuning Recommendations

1. **Single-process ASGI concurrency (`p95 = 584.72 ms`, `p99 = 747.70 ms`):** Each VU executes 8–9 sequential calls against a single local `uvicorn` container. In production deployment, configure `--workers` sizing matched to container vCPU (keeping DB connection pool size within Neon's connection limit via Neon pooled endpoints).
2. **Firebase Emulator token verification overhead on authenticated endpoints:** Every authenticated request verifies RS256/emulator JWTs and checks Redis revocation keys. Production JWKS caching is in-memory in `firebase-admin`, but cold-start jitter should be monitored via `/readyz` and request latency logs (`duration_ms`).
3. **Catalog & Analytics reads:** `GET /v1/categories` and `GET /v1/filters/meta` change infrequently and are strong candidates for short-TTL Redis response caching if beta discovery traffic scales beyond 50+ concurrent VUs.
4. **Rate-limit awareness:** `discovery_read` enforces `120 requests / 60s` per `user:{id}` (or client IP when anonymous). Load scripts targeting shared anonymous IPs will trigger HTTP `429` above `120 req/min` per IP; authenticated multi-user VU workloads accurately isolate per-student quotas.

---

## 4. Reproducing Locally

```powershell
# 1. Start the local stack cleanly
docker compose up -d --wait

# 2. Seed synthetic load-test fixtures
backend\.venv\Scripts\python.exe scripts\load\seed_load_data.py

# 3. Execute the 25-VU k6 benchmark
& "C:\Program Files\k6\k6.exe" run --summary-trend-stats="avg,min,med,max,p(90),p(95),p(99)" scripts/load/beta_load_test.js

# 4. Clean up all synthetic users, emulator accounts, and opportunities
backend\.venv\Scripts\python.exe scripts\load\seed_load_data.py --cleanup
```
