# ApplyPilot AI — Frontend

Local-first React + TypeScript + Vite interface for the ApplyPilot FastAPI backend.

## Requirements

- Node.js 20 or newer
- npm
- ApplyPilot repair backend running at `http://localhost:8001`
- Backend API key, if `API_KEY` is configured in the backend `.env`

## Run on Windows PowerShell

Open PowerShell and run:

```powershell
cd D:\08\ApplyPilotAI\applypilot_repair\frontend

# Create the local environment file once.
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}

npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

The Vite development server proxies `/api/*` and `/health` to `http://127.0.0.1:8001`. This keeps browser requests same-origin and avoids requiring a separate CORS change for the local frontend.

The default `.env.example` contains:

```env
VITE_API_BASE_URL=/api/v1
```

If the backend uses a different address, update `vite.config.ts` (`backendProxy.target`) and restart Vite.

## Build and preview

```powershell
npm run build
npm run preview
```

The production build is written to `dist`. The Vite preview server also proxies API requests to the local backend at port `8001`.

## API key

If the backend has `API_KEY` configured:

1. Open ApplyPilot.
2. Select **Settings & connection** in the left navigation.
3. Paste the matching backend API key.
4. Save settings.

The key is stored in this browser's local storage and sent in the `X-API-Key` request header. Do not share the key or commit it to source control. Leave it blank if the backend does not require authentication.

## Included screens and workflows

- Overview dashboard and recent notifications
- Job discovery, search, filtering, manual job import and match details
- Match review, CV selection and application preparation
- Application tracker and editable cover letter, email, question answers and post-submission outcomes
- Grounding-warning review and explicit human approval
- CV upload, extracted-text preview, activate/deactivate and delete
- Candidate profile and role preferences
- Application follow-up date and notes

## Human-in-the-loop safety

- ApplyPilot does not submit job applications automatically.
- Approval only approves the prepared materials.
- The employer page is unlocked only after approval.
- The user must submit on the employer's website themselves.
- The user must explicitly confirm that they submitted manually before the tracker records a submitted date.
- CV files are existing user documents; this frontend does not rewrite or replace the original CV.

## Notes

- This ZIP contains the frontend only. It does not include the backend, database, n8n workflows, secrets, or user CV files.
- The frontend uses the backend API routes already integrated into the repair project. Runtime compatibility still depends on the backend container being up and healthy.
