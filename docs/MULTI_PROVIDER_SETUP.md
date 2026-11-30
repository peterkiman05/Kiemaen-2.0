# KIEMAEN 2.0 — independent runtime

This repository and Render service are separate from the original Kiemaen project. Changes here do not modify `peterkiman05/kiemaen-ai`.

## External AI providers
Configure provider API credentials in Render **Environment**, never in Git or chat:
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `ANTHROPIC_API_KEY`

Optional model overrides:
- `KIEMAEN_OPENAI_MODEL`
- `KIEMAEN_GEMINI_MODEL`
- `KIEMAEN_ANTHROPIC_MODEL`

Provider API usage can be billed separately from consumer chat subscriptions. Set provider billing/usage caps yourself. KIEMAEN does not create provider keys or enable paid billing.

## Delegation API
Authenticated endpoints under `/api/delegation`:
- `GET /status` — configured provider names (never returns secret values)
- `POST /tasks` — submit work
- `GET /tasks` — recent tasks for the signed-in user
- `GET /tasks/{task_id}` — task result/status
- `POST /tasks/{task_id}/verify` — submit evidence after independently checking the deliverable

Single-provider task example:
```json
{"prompt":"Research and prepare a short comparison with source links.","task_type":"research","provider":"gemini"}
```

Parallel provider consultation (all requested keys must be configured):
```json
{"prompt":"Review this plan for correctness, risks, and missing steps.","task_type":"analysis","providers":["openai","gemini","anthropic"]}
```

Use the interactive API page at `/docs` after signing in; select `POST /api/delegation/tasks`, submit the JSON, then poll the returned `status_url`. A provider response is not proof that an external action was executed. Tasks remain `awaiting_verification` until the user submits evidence. This is a deliberate confirmation gateway.

## Reliability boundary — still being upgraded
The task queue currently runs inside the web process and stores records in SQLite at `/tmp/kiemaen2_tasks.sqlite3`. Render's filesystem is ephemeral by default, so task history can disappear after a restart or deploy. FastAPI in-process background work is suitable for small operations, not durable long-running agent jobs. Do not rely on this prototype for unattended, irreversible operations. A persistent database/managed queue and separate worker are the next reliability upgrade.

## Render
Service: `Kiemaen-2.0-2`, branch `main`, free plan.
Build: `pip install -r requirements.txt`
Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
