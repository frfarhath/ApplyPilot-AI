ApplyPilot AI
A local-first AI career co-pilot for job discovery, eligibility screening, explainable matching, CV recommendation, application preparation and tracking.
ApplyPilot prepares and organizes applications. It does not automatically submit applications. The candidate reviews materials, approves them, opens the employer's application page and confirms manual submission.

Problem and solution
Job seekers often search across multiple job boards, compare requirements manually, maintain several CV versions, rewrite similar application messages and track application progress in separate places. ApplyPilot consolidates these activities in one workspace.

The system discovers jobs from supported public sources or manual entries, normalizes listings, extracts requirements, evaluates eligibility, calculates a weighted match score, recommends an existing CV, prepares draft materials using local Ollama models and records the candidate's review and application progress.
Features evidenced in the source
Feature	Implementation
Job discovery	Himalayas, configured Greenhouse boards, configured Lever companies, RSS and manual import
Processing	Requirement extraction and duplicate handling
Eligibility	Rule-based location/title/experience checks
Matching	Weighted score, component breakdown, matched skills and gaps
CV library	PDF/DOCX upload, text and skill extraction
CV selection	Job/CV comparison with optional embedding similarity
Preparation	Ollama-assisted cover-letter/email/question drafting
Grounding	Heuristic warnings for potentially unsupported claims
Review	Edit, approve, reject and state guards
Optional email	SMTP with recipient confirmation and delivery state
Tracking	Manual submission confirmation, follow-up and outcomes
Automation	Six n8n workflow definitions


Architecture
```mermaid
flowchart TD
 UI[React + TypeScript + Vite] <-->|HTTP JSON| API[FastAPI]
 API --> DB[(PostgreSQL)]
 API --> S[Domain services]
 S --> J[Public job sources]
 S --> O[Ollama local models]
 S --> F[CV file storage]
 N[n8n workflows] --> API
 S --> E[Optional SMTP]
 C[Candidate] -->|Manual submission| W[Employer website]
```
Technology stack
- Frontend: React 18, TypeScript 5.7, Vite 6, lucide-react.
- Backend: Python, FastAPI, Uvicorn, Pydantic 2.
- Persistence: SQLAlchemy 2, PostgreSQL 16, psycopg.
- Local AI: Ollama chat model (default llama3.1:8b) and embedding model (default nomic-embed-text).
- Documents: pypdf, python-docx, python-multipart.
- Connectors: httpx, BeautifulSoup, feedparser.
- Automation: n8n.
- Runtime/testing: Docker Compose, uv, pytest.
The supplied source does not establish use of LangChain, LangGraph, a vector database or a cloud LLM provider.
Repository structure
backend/app/
├── main.py
├── models.py
├── schemas.py
├── api/router.py
├── api/routes/
├── core/
└── services/
backend/tests/
backend/workflows/
frontend/src/
docker-compose.yml
Local setup
Prerequisites: Python 3.11+, uv, Node.js/npm, PostgreSQL, Docker Compose if using containers, and Ollama if using local AI functions.

Backend (PowerShell):
cd backend
uv sync
Copy-Item .env.example .env
# Configure local values in .env; never commit this file.
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
Frontend:
cd frontend
npm ci
Copy-Item .env.example .env
npm run dev
Open the local URL printed by Vite (the supplied screenshots show 127.0.0.1:5173). Backend health is available at /health; API documentation at /docs.

Docker Compose defines PostgreSQL and backend only. It references an external named volume and a root-level database password variable. Validate before running:
docker compose config
docker compose up --build -d
docker compose ps
Run frontend and n8n separately. Ensure external volumes and environment variables exist.
Configuration
Use the supplied .env.example files as the exact variable-name reference. Important settings include database URL, CORS origins, API-key protection, Ollama URL/model/embedding model/timeout, scoring thresholds and weights, source configuration and optional SMTP settings. Never publish real .env files or credentials. Rotate any credential that may have been included in a shared archive.

Default settings in backend/app/core/config.py: Ollama http://localhost:11434, chat model llama3.1:8b, embedding model nomic-embed-text, timeout 300 seconds, match threshold 60, preparation threshold 70, title threshold 0.6, weights 0.50/0.20/0.15/0.15 for skills/title/experience/qualifications.
API overview
All application routes are included under /api/v1; router-level API-key dependency is configured in backend/app/api/router.py.
Area	Endpoints
Profile	GET/PUT /api/v1/profile
CVs	POST/GET /api/v1/cvs, GET/PATCH/DELETE /api/v1/cvs/{id}, GET /{id}/file, GET /{id}/text
Jobs	GET /api/v1/jobs, POST /ingest, POST /manual, GET /{id}, POST /{id}/reanalyze, /dismiss, /save, /select-cv, PATCH /{id}/cv
Pipeline	POST /api/v1/pipeline/discover, /process, /match, /prepare, /notify
Applications	GET /api/v1/applications, POST /prepare, POST /{id}/approve, /reject, /apply-link, /mark-submitted, PATCH /{id}/materials, /status, /tracking, /recipient
Notifications	GET /api/v1/notifications, /unread-count, POST /read-all, POST /{id}/read
Dashboard	GET /api/v1/dashboard


Use /docs and backend/app/schemas.py for exact request and response contracts.
n8n workflows
- WF-00: manual complete pipeline.
- WF-01: job discovery.
- WF-02: job processing.
- WF-03: job matching.
- WF-04: application preparation.
- WF-05: notifications.
- WF-06: daily complete pipeline.
Import the JSON files in backend/workflows/, configure local backend URL and credentials, inspect each workflow, then validate manual execution before enabling schedules.
Testing
cd backend
uv sync
uv run pytest -q
The archive contains tests/test_units.py, tests/test_api_flow.py and tests/conftest.py. Test existence is not proof of a passing run. Record actual output before publishing a pass count.
Security and limitations
- Protect API keys, SMTP credentials, database passwords and CV files.
- API-key protection is not full user-account authentication or role-based authorization.
- CVs contain personal information; protect local storage and backups.
- Job sources can change or become unavailable.
- Extracted job requirements and CV skills may be incomplete.
- Match scores are heuristics, not hiring probabilities.
- Grounding warnings are heuristic, not a guarantee of factual correctness.
- OCR for scanned/image-only PDFs is not established by the supplied parser.
- Compose does not define frontend or n8n services.
- Production readiness and measured AI quality have not been established.
Screenshots
Place the supplied original screenshots under screenshots/ using these names:
- applypilot-overview.png
- applypilot-discover-jobs.png
- applypilot-best-matches.png
- applypilot-applications.png
- applypilot-cv-library.png
The screenshots show empty-state counters. They evidence UI structure, not successful populated pipeline results.