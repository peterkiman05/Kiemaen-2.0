# KIEMAEN 2.0 goal-alignment audit — 2026-11-30

## User's goal
A command-first personal AI mainframe that accepts an objective, chooses capable specialist AI/tool systems, performs the work, reports progress, and returns independently checkable evidence. Keep original KIEMAEN separate. Keep costs controlled and make consequential actions approval-gated.

## Audit scope and evidence
Reviewed the live GitHub `main` tree (54 tracked files), key application/auth/provider modules, frontend request flow, Render service configuration and deployment history. The latest reviewed app deployment had reached Render's `live` state and app logs showed startup complete and HTTP 200 for the root page. This verifies startup/root availability, not every feature or a real provider task. External API calls, mobile build/install, authenticated user flows and recovery tests were not executed in this audit.

## Findings against the goal

| Goal/control | Observed implementation | Status |
|---|---|---|
| Independent path | Separate `Kiemaen-2.0` repo and Render service, branch `main` | In place; original not modified |
| Main chat | Groq API; quick/deep routing | Works by design; fallback provider APIs are not integrated into normal chat model routing |
| Multi-AI delegation | OpenAI/Gemini/Anthropic API calls; parallel consultation | Implemented at API layer; no provider consumer-app/browser action access |
| Use from chat | Previously no task command wired to the chat route | Added explicit `DELEGATE:` command and task status/attestation commands |
| Auth | Browser UI uses legacy `session_token`; delegation previously only expected `session_jwt` | Fixed delegation to accept both authenticated cookie paths |
| Task completion truth | User evidence attestation | Safe but self-reported; not independent tool evidence |
| Queue durability | Database-backed task/event tables, polling worker, startup re-queue of interrupted tasks and bounded retry count | Improved; persistence depends on `DATABASE_URL`/`KIEMAEN_TASK_DATABASE_URL`; fallback SQLite is still ephemeral, and worker is single-process |
| Persistent DB | Conversation memory and delegation queue can use configured PostgreSQL; browser accounts/sessions/planner remain legacy SQLite | Partial; account/session persistence and planner migration remain open |
| Actual external execution | Native provider web-search tools are enabled for research; no complete MCP/REST action catalog or browser/repo/deploy action receipts | Critical gap remains for actions, research capability improved |
| Tool safety | Some existing admin/device scoping, but no universal approval workflow around agent tool calls | Partial |
| Verification/testing | Startup logs/root 200; no end-to-end provider or mobile acceptance suite | Insufficient evidence for production autonomy |
| Replica completeness | Selected source mirror, not byte-for-byte parity; 54 tracked files | Not a complete exact replica |

## Research: production pattern that best matches the goal

Use a **durable parent workflow + specialist model/tool workers + policy/evidence boundary**, not a free-running model loop.

1. **Orchestrator owns the task lifecycle.** Store task ID, owner, request, state, attempt, deadline, provider/model, costs, event sequence and output artifact references. Model responses are untrusted proposals; the orchestrator validates schemas and permissions.
2. **Durable execution and recovery.** Persist queued/running/approval/waiting/completed states. Use idempotency keys, retries with bounded backoff, cancellation and recovery after process restarts. Temporal documents durable agent workflows that resume after crashes and human approval waits. The first no-new-paid-service step—reuse configured PostgreSQL and implement a DB-backed polling queue with startup recovery—has now been added. The next reliability step is lease/locking, idempotency and a separate worker when budget permits.
3. **Tool interface rather than “AI API magic.”** Model APIs provide reasoning/generation. Real browser, repository, deployment and device work requires explicitly authorized connector/tool adapters. MCP is a suitable standard tool interface; do not grant a general-purpose model unrestricted credentials.
4. **Risk-calibrated human approval.** Read-only research can be autonomous. Changes to files/repositories, deployments, sending messages, device actions and any financial/destructive operation should present a concrete action preview, exact target, scope and rollback/evidence, then pause for approval. Re-approval is required if the proposed action changes.
5. **Provider/model lifecycle and cost.** Pin active, low-cost models, keep model IDs configurable, and route one provider by default. Multi-provider calls should be opt-in so setting three keys does not triple every task's cost. OpenAI's model catalogue now lists GPT-6 Luna as its cost-sensitive model; Gemini lists Flash-Lite for cost-sensitive high-volume tasks; Anthropic's current model lifecycle lists Haiku 5.5 as active and Claude 3.7 Sonnet as retired. The code defaults were refreshed accordingly.\n6. **Evidence receipts.** Capture authoritative outputs: Git commit, CI result, deployment ID and health check, generated artifact hash/link, device command acknowledgement. Mark completion only when the tool result meets the task's acceptance criteria; the model cannot self-certify.
7. **Observability and evals.** Record provider latency/errors, tool calls, approvals, retries, task budget, outcome and user correction. Add regression tests for auth isolation, prompt injection, partial provider failure, duplicate requests, rejected approvals and crash recovery.

Primary references:
- OpenAI Agents SDK approval/guardrail pattern: https://developers.openai.com/api/docs/guides/agents/guardrails-approvals
- OpenAI Agents SDK tracing: https://openai.github.io/openai-agents-python/tracing/
- Temporal durable AI workflows: https://docs.temporal.io/ai
- Production agent boundary, validation and idempotency: https://docs.conductor-oss.org/devguide/ai/production-agent-architecture.html
- Render filesystem persistence limits: https://render.com/docs/disks and https://render.com/docs/deploys
- MCP overview/spec project: https://modelcontextprotocol.io/\n- OpenAI model catalogue and API model availability: https://developers.openai.com/api/docs/models and https://developers.openai.com/api/docs/deprecations\n- Gemini current models and API interface guidance: https://ai.google.dev/gemini-api/docs\n- Anthropic model lifecycle/deprecation registry: https://platform.claude.com/docs/en/about-claude/model-deprecations

## Changes executed in this audit
- Delegation auth now recognizes the browser's existing `session_token` as well as `session_jwt`, and task ownership remains server-derived.
- Reusable task submit/read/attest helpers were added.
- Chat now supports explicit `DELEGATE:`, `AI_TASK_STATUS:` and `VERIFY_AI_TASK:` commands; task type is classified to choose a specialist model provider.
- Default delegation now makes one provider API call only; parallel fan-out is reserved for explicit provider lists, preventing accidental 2–3x API usage.
- The Android account WebView and wake-word service were found pointing at the original Kiemaen host. Both now target the independent 2.0 Render URL; the independent sitemap was corrected too.
- `/capabilities` was rewritten to report configured provider names without exposing keys and to list the major limitations honestly.
- Chat exception handling now logs server-side and returns a sanitized HTTP 500 instead of exposing raw internal exception text in a successful HTTP response.
- Delegation now stores task/event records in the configured PostgreSQL URL when present, runs a database polling worker, requeues interrupted tasks on startup, and limits worker retries. The local/Render fallback remains SQLite.
- Research tasks now use provider-hosted web search/grounding for OpenAI, Gemini and Anthropic, with citation URLs collected into the returned deliverable. Anthropic searches are capped per task; provider costs remain separate.
- Added per-account task budget (5/hour), provider output token caps, provider model lifecycle refresh and safer specialist system instructions.
- The latest `/capabilities` endpoint reports actual task-storage mode and database readiness without exposing secrets.
- Setup/README now document the user workflow, API billing separation and current durability boundary.

## Deployment caveat
The source changes listed above are committed to GitHub main. Render deploys are triggered automatically; at the last check, the most recent commit was still building/queued, so I have not verified that the complete final commit is live. Do not treat them as live until the matching Render deploy is `live` and its logs show startup complete. The Android URL correction also requires a fresh APK build and installation; the repository does not have a checked-in CI workflow or Gradle wrapper, and no APK build was verified.

## Next highest-value implementation (not yet complete)
- Add idempotency keys, task leases/atomic multi-instance claims, retry backoff, cancellation, task deadlines and separate worker deployment.
- Build a typed connector/tool registry with least-privilege grants, approval pauses, audit events and external action receipts.
- Add task UI with live progress, cancel/retry, artifacts and approval cards.
- Test actual provider calls with configured keys without revealing them; run authenticated end-to-end, restart-recovery and Android companion acceptance tests.
- Finish source-parity inventory and install/build test for Android. Do not claim exact replica until file/feature parity is reconciled.
