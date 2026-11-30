# KIEMAEN 2.0 — independent runtime

This repository is an independent deployment of the Kiemaen web/backend and companion foundations. It does not write to the original `peterkiman05/kiemaen-ai` repository or its Render service.

## External AI delegation
The authenticated API is mounted at `/api/delegation`:
- `GET /status` — provider-key presence and verification policy
- `POST /tasks` — enqueue a prompt for a configured provider
- `GET /tasks` and `GET /tasks/{task_id}` — owned task status and result
- `POST /tasks/{task_id}/verify` — user submits evidence after independently checking the deliverable

Set provider API credentials only in Render **Environment** (never commit or paste keys into source):
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `ANTHROPIC_API_KEY`

Optional model overrides: `KIEMAEN_OPENAI_MODEL`, `KIEMAEN_GEMINI_MODEL`, `KIEMAEN_ANTHROPIC_MODEL`.
A ChatGPT or Gemini consumer subscription does not automatically include API credits; provider API usage may incur separate charges. Configure only providers you intend to use and set billing/usage limits at each provider.

## Important task semantics
A provider response means only **response received**; it does not prove that the provider changed a repository, deployed code, operated a phone, or completed another external action. The task remains `awaiting_verification` until the signed-in user submits evidence. The current task queue is in-process with SQLite at `/tmp/kiemaen2_tasks.sqlite3`; it is a first-stage queue, not yet a durable distributed worker. Render's ephemeral filesystem can lose task history on restart/deploy. Do not use it for irreversible or unattended actions.

## Render
Python web service, branch `main`, build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`. Free plan. Provider keys are intentionally not present in the repository.
