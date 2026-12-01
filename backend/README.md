# ApplyPilot AI — n8n Workflows

These workflows were generated against the uploaded `applypilot-backend` source ZIP.
They call the backend's existing `/api/v1/pipeline/*` endpoints. They do not introduce new API routes.

## Included workflows

| File | Purpose | Backend endpoint |
|---|---|---|
| `WF-00-complete-pipeline-manual.json` | Runs the entire pipeline in order | discover → process → match → prepare → notify |
| `WF-01-job-discovery.json` | Collect jobs from configured sources | `POST /api/v1/pipeline/discover` |
| `WF-02-job-processing.json` | Normalize, deduplicate and extract requirements | `POST /api/v1/pipeline/process?limit=100` |
| `WF-03-job-matching.json` | Sri Lanka eligibility checks and weighted matching | `POST /api/v1/pipeline/match?limit=100` |
| `WF-04-application-preparation.json` | Select best existing CV and draft materials | `POST /api/v1/pipeline/prepare?limit=10&prepare_materials=true` |
| `WF-05-notifications.json` | In-app notifications, optional email digest and follow-ups | `POST /api/v1/pipeline/notify` |
| `WF-06-complete-pipeline-daily.json` | Full pipeline daily at 08:00 Asia/Colombo | Same five endpoints in sequence |

All workflows are imported **inactive**. WF-06 is intentionally inactive until you test the manual workflows.

## 1. Start the backend

In Windows PowerShell:

```powershell
cd D:\08\ApplyPilotAI\applypilot
docker compose up -d db ollama backend
docker compose ps
```

Check:

- Backend health: `http://localhost:8000/health`
- Swagger: `http://localhost:8000/docs`
- n8n: `http://localhost:5678`

The n8n HTTP Request nodes use:

```text
http://host.docker.internal:8000/api/v1
```

This is intentional: n8n runs inside Docker, so `localhost` inside n8n would refer to the n8n container, not the backend container. On Docker Desktop for Windows, `host.docker.internal` reaches the host-published backend port.

## 2. Import the workflows

1. Open `http://localhost:5678`.
2. Open **Workflows**.
3. Choose **Import from File** from the workflow menu.
4. Import the JSON files from this folder. Import `WF-00` and the five individual workflows first.
5. Open each imported workflow and confirm the HTTP Request node URL starts with `http://host.docker.internal:8000/api/v1`.

Importing a JSON file creates a workflow in n8n; it does not run it automatically.

## 3. Configure the API key

Each HTTP Request node contains this placeholder in the `x-api-key` header:

```text
REPLACE_WITH_YOUR_BACKEND_API_KEY_IF_API_KEY_IS_CONFIGURED
```

Your backend's `require_api_key` implementation disables authentication when `API_KEY` in `backend/.env` is empty.

- If `API_KEY=` is empty, you can leave the placeholder; the backend ignores the header.
- If `API_KEY` has a value, replace the placeholder in each HTTP Request node with that exact value. Do not share the key or commit it to Git.
- The full pipeline workflows contain five HTTP Request nodes each. Configure all five nodes in WF-00 and WF-06 if you intend to use them.

If you change the backend `.env`, recreate the backend container:

```powershell
cd D:\08\ApplyPilotAI\applypilot
docker compose up -d --force-recreate backend
```

## 4. Configure discovery sources

The backend supports:
- Himalayas public jobs API (enabled by default).
- Greenhouse public job-board API, when `GREENHOUSE_BOARDS` is configured.
- Lever public postings API, when `LEVER_COMPANIES` is configured.
- RSS/Atom feeds, when `RSS_FEEDS` is configured.
- LinkedIn jobs/posts are **manual imports only**; this backend does not scrape LinkedIn.

These settings are comma-separated in `backend/.env`, for example:

```env
GREENHOUSE_BOARDS=company-board-slug
LEVER_COMPANIES=company-slug
RSS_FEEDS=https://example.com/jobs.rss
```

Only enter board slugs, company slugs and feeds you are permitted to use. Recreate the backend after editing `.env`.

## 5. Complete prerequisites before matching/preparation

Before running WF-03 and WF-04:

1. Complete the candidate profile in the ApplyPilot UI.
2. Upload at least one existing PDF or DOCX CV in the CV Library.
3. Ensure Ollama is running and the configured model is available.

The backend defaults to `llama3.1:8b`. If it has not been pulled yet:

```powershell
cd D:\08\ApplyPilotAI\applypilot
docker compose exec ollama ollama pull llama3.1:8b
```

WF-04 only prepares materials for jobs that meet the backend's configured `PREPARE_THRESHOLD` (default 70), and it needs a complete candidate profile. It selects an existing CV; it does not rewrite or generate CV files.

## 6. Recommended test order

Run each workflow manually, in this order:

1. **WF-01** — check that the discovery response reports received/created/skipped jobs. Himalayas is the default source; other connectors need configuration.
2. **WF-02** — check `examined`, `processed`, `duplicates` and `failed`.
3. **WF-03** — check `matched`, `filtered_out` and `failed`.
4. **WF-04** — check `cv_selected`, `prepared`, `skipped` and `failed`.
5. **WF-05** — check notification counts and whether the optional email digest was sent.
6. **WF-00** — run the entire sequence after the individual stages work.

If a node fails, open its execution details and inspect the HTTP status and response body. Also check backend logs:

```powershell
cd D:\08\ApplyPilotAI\applypilot
docker compose logs -f backend
```

## 7. Safety and behavior

- These workflows only call the backend's discovery, processing, matching, preparation and notification endpoints.
- They do **not** submit applications, click employer apply buttons, or mark applications as submitted.
- Application materials remain drafts until a person reviews and approves them in ApplyPilot.
- The actual employer submission remains a manual action.
- The CV library is read-only with respect to CV content; CV files are not generated or rewritten.
- Email notifications are sent only if SMTP settings and `NOTIFY_EMAIL_TO` are configured in the backend `.env`.

## Notes

- The backend source currently exposes the pipeline endpoints used here under `/api/v1/pipeline`.
- WF-06 is scheduled for 08:00 daily in `Asia/Colombo`, but is imported inactive. Activate it only after WF-00 has completed successfully and you are comfortable with unattended discovery and draft preparation.
- If your n8n version reports a node-version compatibility warning, open the affected node, let n8n migrate/update it, then save the workflow.
