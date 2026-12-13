# DeadlineX — Local Founder Testing Guide (Windows 11)

This guide explains how to run, populate, test, stop, and reset the complete **DeadlineX** application locally on **Windows 11** using **PowerShell**—without deploying anything, modifying production Neon databases, or using real Firebase/Resend credentials.

---

## 1. Prerequisites (Windows 11)

- **Docker Desktop for Windows** (running with WSL 2 backend; provides `docker` and `docker compose`)
- **Node.js 20+** and **npm** (used by the Vite React frontend dev server)
- **Git for Windows**
- **Optional (only for running backend pytest directly on host):** Python `3.10+` (`backend/.venv`)

---

## 2. Environment Setup

1. If `.env` does not exist yet at the repository root, `.\scripts\dev-start.ps1` copies `.env.example` $\rightarrow$ `.env` automatically on first run.
2. **Important local database rule:**
   - Docker containers (`backend`, `worker`, `beat`) always isolate to the local Docker PostgreSQL container (`postgres:5432/deadlinex`), Redis (`redis:6379`), Firebase Auth Emulator (`firebase-emulator:9099`), and Mailpit (`mailpit:1025`).
   - If your root `.env` temporarily points `DATABASE_URL` to a remote Neon URL, direct host-side Python commands would target that host unless overridden. `.\scripts\dev-start.ps1` and `.\scripts\dev-status.ps1` print a clear warning whenever `.env` points off-machine, and `python -m app.cli demo-seed` refuses to run outside `APP_ENV=local` and local database hosts (`localhost` / `127.0.0.1` / `postgres`).

---

## 3. One-Command Startup, Stop, Status & Reset

Run all commands from the repository root in PowerShell (`c:\Users\ankes\OneDrive\Desktop\DeadlineX`):

- **Start full local environment (Docker stack + migrations + catalog/source bootstrap + Vite dev server):**
  ```powershell
  .\scripts\dev-start.ps1
  ```
  - Optional switches: `-SkipSeed` (skip `bootstrap-sources`), `-WithDemoSeed` (also insert idempotent `[DEMO]` records for offline exploration), `-NoFrontend` (start Docker stack only and return to shell), `-Build` (force image rebuild).
- **Check health of all local services, HTTP probes, and Celery workers:**
  ```powershell
  .\scripts\dev-status.ps1
  ```
- **Stop local services cleanly without deleting local database/Redis data:**
  ```powershell
  .\scripts\dev-stop.ps1
  ```
- **Reset local environment destructively (deletes Postgres, Redis, and Emulator state, re-migrates, and re-seeds fresh demo data):**
  ```powershell
  .\scripts\dev-reset.ps1
  ```
  - Prompts you to type `RESET` before wiping volumes (`-Force` skips prompt).

---

## 4. Local Application URLs

| Service | Local URL | Purpose |
| :--- | :--- | :--- |
| **DeadlineX Web App** | `http://localhost:5173` | React + Vite frontend (Student & Admin UI) |
| **Backend API Root** | `http://localhost:8000` | FastAPI HTTP API |
| **Swagger / OpenAPI Docs** | `http://localhost:8000/docs` | Interactive API documentation |
| **API Readiness Probe** | `http://localhost:8000/readyz` | PostgreSQL + Redis connectivity check |
| **Firebase Auth Emulator UI** | `http://localhost:4000/auth` | Inspect emulator users & toggle email verification |
| **Mailpit Email Inbox UI** | `http://localhost:8025` | View locally captured reminder/system emails |

---

## 5. Creating Test Accounts (Student & Admin)

### A. Create a Student Account & Verify Email
1. Open `http://localhost:5173/signup` and create an account with email/password (for example, `founder-student@example.edu.in`) or via Google sign-in in the Emulator.
2. Complete the 4-step onboarding wizard (all 6 required academic fields + optional skills/interests/preferences).
3. **Verify Email in Firebase Auth Emulator (choose either method):**
   - **Option 1 (Visual Emulator UI):** Open `http://localhost:4000/auth`, select your user row, edit the user, and check **Email verified**.
   - **Option 2 (Generated Verification Link):** Check the Emulator OOB link directly in PowerShell:
     ```powershell
     Invoke-RestMethod http://localhost:9099/emulator/v1/projects/deadlinex-local/oobCodes | Select-Object -ExpandProperty oobCodes | Format-List email,requestType,oobLink
     ```
     Open the `oobLink` in your browser.
4. Return to DeadlineX (`http://localhost:5173/app`) and click **`I've verified — refresh`** in the yellow verification banner. Email reminders and inaccuracy reporting are now unlocked.

### B. Promote an Account to Admin
DeadlineX has no HTTP endpoint to elevate roles (`DEC-009`). To test Admin workflows:
1. First register/sign in with a second account (e.g., `founder-admin@example.edu.in`) on `http://localhost:5173/signup` so it syncs into PostgreSQL (and verify its email in the Emulator UI).
2. Promote that account via the Docker backend CLI:
   ```powershell
   docker compose exec -T backend python -m app.cli promote-admin founder-admin@example.edu.in
   ```
3. Refresh the browser or log out and log back in as `founder-admin@example.edu.in`. The **Admin** navigation item will appear and `/admin` routes (`/admin`, `/admin/reports`, `/admin/sources`, `/admin/ingestion`, `/admin/analytics`, `/admin/audit-logs`) will unlock.

---

## 6. Seeded Demo Data Summary (`demo-seed`)

Running `.\scripts\dev-start.ps1 -WithDemoSeed` (or `docker compose exec -T backend python -m app.cli demo-seed`) safely inserts idempotent **fictional** demo records labeled `[DEMO]` with `demo.deadlinex.invalid` URLs (kept off by default so real pending records stay isolated):

- **10 Verified Active Opportunities:**
  - Software Engineering internships (remote Python/FastAPI + Bengaluru on-site React/TypeScript)
  - AI/ML internships (Hyderabad hybrid AI + remote Data Science with unmapped `min_cgpa`)
  - Electrical Engineering internships (Pune on-site EV Embedded Firmware + Bengaluru hybrid VLSI Verification)
  - Hackathons (urgent 2-day hybrid campus hackathon + rolling hackathon with unspecified eligibility)
  - Scholarships (UG STEM merit scholarship with income/percentage/citizenship criteria + PG grant targeting MCA/M.Sc. so B.Tech profiles see clear Not Eligible reasons)
- **Additional Lifecycle & Admin Demo Records:**
  - Pending-verification opportunities queued in `/admin`
  - An expired opportunity (`verification_status = 'expired'`) excluded from active feed
  - 2 ingestion sources in `/admin/sources` (paused locally so Beat does not poll `.invalid` hosts: 1 healthy RSS source + 1 failing API source with 3 consecutive failures and failure log)
  - 2 pending ingestion submissions in `/admin/ingestion` (1 complete candidate + 1 low-confidence warning candidate)

---

## 7. Inspecting Reminders & Emails in Mailpit

1. Save or track an active opportunity, or create a custom reminder at `http://localhost:5173/reminders` (make sure your email is verified in step 5A).
2. Celery Beat schedules `deadlinex.reminders.fire_due` and `deadlinex.notifications.dispatch_pending_emails` every `60s`.
3. Once fired, check in-app notifications at `http://localhost:5173/reminders` and view rendered emails in **Mailpit** at `http://localhost:8025`.

---

## 8. Running Local Automated Tests

- **Backend tests (always run against an isolated test DB such as `deadlinex_pytest`, never `deadlinex`, so local real opportunities stay untouched):**
  ```powershell
  docker compose exec -T postgres psql -U deadlinex -d postgres -c "DROP DATABASE IF EXISTS deadlinex_pytest WITH (FORCE);"
  docker compose exec -T postgres psql -U deadlinex -d postgres -c "CREATE DATABASE deadlinex_pytest;"
  cd backend
  $env:APP_ENV="test"
  $env:DATABASE_URL="postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex_pytest"
  $env:DATABASE_DIRECT_URL="postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex_pytest"
  $env:DATABASE_URL_UNPOOLED="postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex_pytest"
  $env:REDIS_URL="redis://localhost:6379/1"
  .\.venv\Scripts\python.exe -m ruff format --check .
  .\.venv\Scripts\python.exe -m ruff check --no-cache .
  .\.venv\Scripts\python.exe -m mypy app
  .\.venv\Scripts\python.exe -m alembic upgrade head
  .\.venv\Scripts\python.exe -m alembic check
  .\.venv\Scripts\python.exe -m pytest -v
  ```
- **Restart workers before Playwright E2E:**
  ```powershell
  docker compose up -d --wait backend worker beat
  cd frontend
  npm run lint
  npm run typecheck
  npm test
  npm run build
  npm run test:e2e
  ```

---

## 9. Troubleshooting Common Windows 11 Issues

- **`This localhost page can’t be found` on `http://localhost:5173`:** Run `.\scripts\dev-start.ps1` (or `npm --prefix frontend run dev` without `-- --port 5173`, which Windows PowerShell 5.1 misparses into `vite 5173`). If a stale Vite process is bound to port `5173`, `.\scripts\dev-start.ps1` clears it automatically.
- **`Docker daemon is not running`:** Launch **Docker Desktop**, wait until the whale icon shows *Engine running*, then re-run `.\scripts\dev-start.ps1`.
- **Port conflict (`5432`, `6379`, `8000`, `9099`, `4000`, `8025`, or `5173` already in use):** Stop conflicting local Postgres/Redis/Node services or run `.\scripts\dev-stop.ps1` first.
- **`demo-seed` refuses to run with non-local DB host error:** Run via Docker (`docker compose exec -T backend python -m app.cli demo-seed`) or point `DATABASE_URL` in `.env` at `localhost:5432/deadlinex`.
- **Verification / email lock stays visible after clicking link:** Click **`I've verified — refresh`** on the banner, or verify the account inside `http://localhost:4000/auth` first and click refresh.
- **Want a clean slate after testing:** Run `.\scripts\dev-reset.ps1` and type `RESET`.
