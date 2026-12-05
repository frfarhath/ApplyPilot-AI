# ApplyPilot AI

**A local-first, human-in-the-loop job-application assistant.**
ApplyPilot discovers jobs from permitted sources, filters them for a Sri Lanka-based candidate, scores them against your profile, picks the best of *your own existing CVs*, and prepares grounded application drafts — then stops and waits for **you** to review, approve and submit.

> ApplyPilot never submits an application by itself, never rewrites or generates a CV, and never invents facts about you.

---

## Features

| Area | What it does |
|---|---|
| **Discovery** | Himalayas public API, Greenhouse and Lever public boards, RSS/Atom feeds, and manual import (LinkedIn jobs/posts are *manual paste only* — no scraping) |
| **Processing** | HTML clean-up, de-duplication (company+title hash and canonical URL), quick rule-based pre-filter, LLM requirement extraction (skills, years, qualifications) |
| **Eligibility** | Rule-based checks for region locks, citizenship/work-authorisation, on-site roles; the local LLM is used only when the rules are inconclusive |
| **Matching** | Weighted score: skills 50%, title 20%, experience 15%, qualifications 15%; skill-gap list and deterministic explanation |
| **CV selection** | Ranks your uploaded CVs by required/preferred skill coverage (65%) and embedding similarity (35%); you can override the choice |
| **Preparation** | Cover letter, email draft and answers built only from your profile + selected CV; a grounding check flags unverified numbers and skills |
| **Human review** | Edit, approve or reject drafts; the employer link unlocks only after approval; you confirm manual submission |
| **Application tracker** | Status, review state, follow-up date, notes, event history; applications can be deleted from the tracker |
| **Optional employer email** | Off by default. Sends the *approved* email with the selected **PDF** CV, with an atomic send-claim and an "uncertain" state so nothing is ever double-sent |
| **Automation** | Database-backed pipeline runs with leases, per-job retries with exponential back-off, stage time budgets, run history and failed-job retry |
| **Notifications** | In-app panel plus optional email digest and follow-up reminders |

## Architecture

```mermaid
flowchart LR
    UI[React + Vite UI] -->|REST /api/v1| API[FastAPI backend]
    N8N[n8n workflows] -->|REST /pipeline/*| API
    API --> DB[(PostgreSQL)]
    API -->|chat + embeddings| OLL[Ollama<br/>llama3.1:8b / nomic-embed-text]
    API -->|public APIs / feeds| SRC[Himalayas · Greenhouse · Lever · RSS]
    API -->|optional SMTP| MAIL[Email]
```

Pipeline stages (each is one n8n workflow and one backend endpoint):

`WF-01 Discover → WF-02 Process → WF-03 Match → WF-04 Prepare → WF-05 Notify → (you) Review → Approve → Submit manually`

## Tech stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2, Pydantic v2, psycopg 3, httpx, pypdf, python-docx, BeautifulSoup, feedparser
- **Database:** PostgreSQL (SQLite in-memory for tests); versioned SQL migrations
- **AI:** Ollama only (chat model `llama3.1:8b`, embeddings `nomic-embed-text`) — everything runs locally
- **Orchestration:** n8n (Docker)
- **Frontend:** React 18, TypeScript, Vite, lucide-react
- **Tooling:** uv, npm, pytest, Docker Compose

## Repository layout

```
backend/
  app/
    api/routes/      profile, cvs, jobs, applications, notifications, dashboard, pipeline
    core/            config, database, security (optional API key), errors
    services/        connectors, processing, eligibility, matching, cv_selector,
                     preparation, employer_email, notifications, automation, ollama
    models.py  schemas.py  main.py
  migrations/        0001_pipeline_automation.up.sql / .down.sql
  scripts/migrate.py
  tests/
frontend/            React + TypeScript + Vite UI
n8n/                 WF-00 … WF-06 workflow JSON files
```

## Getting started

### Prerequisites
Docker Desktop, Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js 20+.

### Ports used (keep these consistent)

| Service | Port |
|---|---|
| Backend API | **8000** |
| Frontend dev server | 5173 |
| n8n | 5678 |
| PostgreSQL | 5432 |
| Ollama | 11434 |

The n8n workflows call `http://host.docker.internal:8000/api/v1`, so the frontend proxy must point to the same backend port (see step 5).

### 1. Start the services
```bash
docker compose up -d db ollama backend
docker compose exec ollama ollama pull llama3.1:8b
docker compose exec ollama ollama pull nomic-embed-text
```

### 2. Configure the backend
Create `backend/.env` (all values are optional except the database):
```env
DATABASE_URL=postgresql+psycopg://applypilot:applypilot@localhost:5432/applypilot
API_KEY=                      # leave empty to disable auth
CORS_ORIGINS=http://localhost:5173
OLLAMA_BASE_URL=http://localhost:11434
CANDIDATE_COUNTRY=Sri Lanka
GREENHOUSE_BOARDS=            # comma-separated board slugs you are allowed to use
LEVER_COMPANIES=
RSS_FEEDS=
# Optional email (notifications + employer email)
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_USE_TLS=true
NOTIFY_EMAIL_TO=
EMPLOYER_EMAIL_ENABLED=false
```

### 3. Apply database migrations
```bash
cd backend
uv sync
uv run python scripts/migrate.py --dry-run
uv run python scripts/migrate.py
```
The backend refuses to start on PostgreSQL until migration `0001` is applied.

### 4. Run the API (only if you are not using the Docker backend)
```bash
uv run uvicorn app.main:app --reload --port 8000
```
Swagger UI: `http://localhost:8000/docs` · Health: `http://localhost:8000/health`

### 5. Run the frontend
Create `frontend/.env.example` (and copy it to `frontend/.env`):
```env
VITE_API_BASE_URL=/api/v1
```
Make sure the proxy in `frontend/vite.config.ts` points at the backend port:
```ts
const backendProxy = {
  target: "http://127.0.0.1:8000",
  changeOrigin: true,
  secure: false
};
```
Then:
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173`. If you set `API_KEY` in the backend, paste the same key under **Settings & connection** in the UI.

### 6. Import the n8n workflows (optional)
Open `http://localhost:5678`, import the JSON files from `n8n/` (all are imported **inactive**), set the `x-api-key` header in each HTTP node if you enabled `API_KEY`, and run **WF-01 → WF-05** manually first. Activate **WF-06** (daily 08:00, Asia/Colombo) only after a full manual run succeeds.

Note: the process stage is called with `limit=5` in the workflows to keep CPU-only Ollama runs short; the backend allows up to 200 per call and loops while `has_more` is true.

## First-run checklist
1. Fill in **Candidate profile** (name, summary, skills, verified facts, target titles).
2. Upload at least one **CV** (PDF or DOCX; use PDF if you want employer email).
3. Run the pipeline from the Overview page (or import a job manually).
4. Review a draft → resolve grounding warnings → **Approve** → open the employer page and submit yourself → click **I submitted manually**.

## API overview

| Prefix | Purpose |
|---|---|
| `/api/v1/profile` | Candidate profile |
| `/api/v1/cvs` | Upload / preview / activate / delete CVs (content is read-only) |
| `/api/v1/jobs` | List, manual import, re-analyse, dismiss, save, CV override |
| `/api/v1/applications` | Prepare, edit, approve/reject, recipient, email, mark submitted, track, delete |
| `/api/v1/notifications` | In-app notifications |
| `/api/v1/dashboard` | Summary counters and top matches |
| `/api/v1/pipeline` | Discover/process/match/prepare/notify, runs, status, settings, retry |

## Testing
```bash
cd backend
uv run pytest
```
Tests use in-memory SQLite and a fake LLM, so no model or database is required.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| **"Method Not Allowed"** when deleting an application (or any new action) | The process answering your frontend's proxy port is an older backend. Open `/docs` on that port and check the route exists, then rebuild: `docker compose up -d --build --force-recreate backend`. Make sure `vite.config.ts` targets that same port and restart `npm run dev`. |
| "Cannot reach ApplyPilot" in the UI | Backend not running, or the Vite proxy port does not match the backend port. |
| `401 Invalid or missing X-API-Key` | `API_KEY` is set in the backend `.env`; enter the same key in **Settings & connection**. |
| Backend exits with "migration 0001 is not applied" | Run `uv run python scripts/migrate.py` against your database. |
| Scheduled run shows `skipped: disabled` | Scheduled automation is off by default (`pipeline_settings.enabled = false`). |
| Pipeline run stuck "running" | Run and stage leases expire automatically (60 / 30 minutes) and are marked `abandoned`. |
| Employer email refused: "not a PDF" | Upload a PDF version of the CV and select it for that job. |
| Ollama timeouts | Use a smaller model or lower per-call limits; stage calls stop at their time budget and continue in the next call. |

## Safety principles
- **Human approval is mandatory.** No endpoint submits an application.
- **No fabricated facts.** Drafts use only the profile and selected CV; numbers and known skills not found in those sources are flagged before approval.
- **CVs are never modified or generated.** ApplyPilot only chooses between files you uploaded.
- **Permitted sources only.** LinkedIn content is imported manually.
- **Safe email.** Disabled by default; a send is claimed atomically and an unknown outcome becomes `uncertain` and needs your explicit decision.
- **Local-first.** Your data and the LLM stay on your machine.
- **Keep secrets out of Git.** Do not commit `backend/.env`, `data/cvs/` (your real CVs) or a real API key inside workflow JSON files.

## Known limitations
- Scanned/image-only PDFs are rejected (no OCR).
- Employer email only attaches PDF CVs.
- Eligibility rules are tuned for a Sri Lanka-based remote candidate.
- Scheduled automation is locked in the UI until the n8n workflows have been tested end-to-end.

## Roadmap
- Scheduled runs driven by `/pipeline/runs/start` from n8n
- Richer analytics (response rates, time-to-reply)
- More permitted job sources
- Interview-prep notes per application