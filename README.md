# DeadlineX

Opportunity discovery, transparent eligibility matching, application tracking, and reliable deadline reminders for Indian college students.

> **Current status:** Phase 1 — Task `P1-01` (Monorepo & local development foundation).

---

## Repository Layout

```text
DeadlineX/
├─ backend/             # FastAPI modular monolith (Python, SQLAlchemy, psycopg 3)
├─ frontend/            # React + TypeScript + Vite + Tailwind CSS SPA
├─ docker/              # Local dev container configs (Firebase Auth Emulator)
├─ docs/                # PRD, audit, architecture, decisions, implementation plan
├─ .github/workflows/   # CI pipeline
├─ docker-compose.yml   # Local Postgres 16, Redis 7, Firebase Emulator, Mailpit, Backend
└─ .env.example         # Environment variable template
```

---

## Prerequisites (Windows 11)

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (running)
- Python 3.10+ (`python --version`)
- Node.js 20+ & npm (`node --version`)

---

## Quick Start (Windows 11 PowerShell)

### 1. Create `.env`

```powershell
Copy-Item .env.example .env
```

### 2. Start infrastructure & backend via Docker Compose

```powershell
docker compose up -d --build
docker compose ps
```

Services started:

| Service | Purpose | Local URL / Port |
|---|---|---|
| `postgres` | PostgreSQL 16 | `localhost:5432` |
| `redis` | Redis 7 | `localhost:6379` |
| `firebase-emulator` | Firebase Auth Emulator (API + UI) | `localhost:9099` / `http://localhost:4000` |
| `mailpit` | Local SMTP & Webmail | `localhost:1025` / `http://localhost:8025` |
| `backend` | FastAPI API | `http://localhost:8000` |

Verify backend health & readiness:

```powershell
Invoke-RestMethod http://localhost:8000/healthz
Invoke-RestMethod http://localhost:8000/readyz
```

### 3. Run Frontend locally (Vite dev server)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Running Backend Locally Without Containerizing the API (Optional)

If you prefer running FastAPI directly on Windows while keeping Postgres/Redis/Firebase/Mailpit in Docker:

```powershell
docker compose up -d postgres redis firebase-emulator mailpit
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

---

## Lint, Typecheck & Tests

### Backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
ruff check .
ruff format --check .
mypy app
pytest
```

### Frontend

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

---

## Documentation

- [docs/prd.md](docs/prd.md) — Product Requirements Document
- [docs/PRD_AUDIT.md](docs/PRD_AUDIT.md) — PRD contradictions, risks, and resolutions
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System architecture & module boundaries
- [docs/DECISIONS.md](docs/DECISIONS.md) — Key technical & product decisions
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) — Phased implementation plan
