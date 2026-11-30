# KIEMAEN 2.0 — independent runtime

This repository and Render service are separate from the original Kiemaen project. Changes here do not modify `peterkiman05/kiemaen-ai`.

## Use delegation directly from chat
Sign in to the KIEMAEN 2.0 browser app, then send one of these commands:

```text
DELEGATE: Research the best approach and return a sourced plan.
DELEGATE [openai,gemini]: Critique this architecture and identify risks.
AI_TASK_STATUS: <task-id>
VERIFY_AI_TASK: <task-id> | describe the evidence you personally checked
```

If no providers are named, KIEMAEN selects one specialist provider by task type (research → Anthropic, coding → OpenAI, analysis → Gemini; falls back to the first configured provider). This is deliberately one API call by default to control cost. The `[openai,gemini]` form requests parallel consultation; all selected keys must be configured and each provider call can incur separate charges. The browser's existing OTP/session cookie is accepted by the delegation endpoints. Tasks are scoped to the authenticated account. A server-side limit currently caps delegated tasks at five per account per hour.

## Provider API credentials
Configure credentials in Render **Environment**, never in Git or chat:
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `ANTHROPIC_API_KEY`

Current low-cost default model IDs are GPT-6 Luna, Gemini 3.5 Flash-Lite and Claude Haiku 5.5. Model IDs are configurable and should be reviewed against provider deprecation notices. Each provider response is capped at 4,096 output tokens.\n\nOptional model overrides:
- `KIEMAEN_OPENAI_MODEL`
- `KIEMAEN_GEMINI_MODEL`
- `KIEMAEN_ANTHROPIC_MODEL`

Research tasks use provider-native web search/grounding where supported and return source links: OpenAI Responses web_search, Gemini Google Search grounding, or Anthropic server-side web_search (bounded to two searches per Anthropic request). Search tools incur additional provider charges; OpenAI/Gemini/Anthropic usage is billed separately from consumer subscriptions. KIEMAEN does not create provider keys or enable paid billing. A per-account task limit (5/hour) and 4,096-token response cap are enforced.

## Verification semantics
Provider output means only that a model generated a response. It does **not** prove the provider edited a repository, deployed code, operated a phone, or completed another external action. A task remains `awaiting_verification` until the signed-in user submits an evidence attestation. The attestation is user-reported, not machine-verified.

## Current reliability boundary
Task state now uses the configured `KIEMAEN_TASK_DATABASE_URL` or `DATABASE_URL` when available, with a SQLite fallback at `KIEMAEN_TASK_DB` or `/tmp/kiemaen2_tasks.sqlite3`. The single-process polling worker claims queued rows from the database, records task events, and re-queues interrupted `running` tasks on startup. This gives restart recovery when the configured database is persistent. If the app is using SQLite fallback on Render's ephemeral filesystem, history can still disappear on restart/deploy. The worker is not yet a separate scalable Render worker and multi-instance locking/idempotency still need hardening. Do not use this stage for irreversible unattended actions.

## Architecture path toward the main goal
1. Durable task state in the existing configured PostgreSQL database, with idempotent enqueue and recovery.
2. A separately managed worker/polling loop with bounded retries, deadlines, cancellation, provider cost ceilings and task event history.
3. A typed tool catalog (MCP or tightly scoped REST adapters) that executes real actions; model API calls alone are not action connectors.
4. Risk policy: read-only research can run automatically; repo writes/deploys/device actions require a preview and explicit approval; destructive/financial actions require a stronger confirmation.
5. Evidence receipts from the tool itself (commit SHA, deploy ID/health result, device command receipt, artifact URL/hash), not a model's self-report.
6. Tests for auth isolation, provider failure/partial success, retry/idempotency, prompt injection in files/web content, approval rejection, and recovery after restart.

## Render
Service: `Kiemaen-2.0-2`, branch `main`, free plan.
Build: `pip install -r requirements.txt`
Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
