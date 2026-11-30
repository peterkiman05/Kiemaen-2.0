# KIEMAEN 2.0

An independent KIEMAEN replica and early multi-provider orchestration runtime. The original `peterkiman05/kiemaen-ai` repository and Render service are not modified by this project.

## Live deployment
- App: https://kiemaen-2-0-2.onrender.com
- Render service: `Kiemaen-2.0-2`
- Source: main branch

## Current functionality
- Existing Kiemaen chat, account/session, validated image/document inputs and Android companion foundation.
- Groq-backed primary chat.
- OpenAI, Gemini and Anthropic **API** task consultation; research tasks can use native grounded search/citations; parallel consultation is explicit and cost-aware.
- Chat task commands: `DELEGATE:`, `AI_TASK_STATUS:`, `VERIFY_AI_TASK:`.

## Important limitations
This is not yet a fully autonomous production agent. Provider APIs generate work products; they are not automatically connected to consumer ChatGPT/Gemini apps or authorized GitHub, browser, deployment or phone action tools. Task state is now database-backed when `DATABASE_URL` is configured, with a polling worker and startup recovery. The SQLite fallback on Render can still lose records. A separate scalable worker, action receipts, sandbox, and machine-verifiable completion are still being built.

See [the setup and architecture guide](docs/MULTI_PROVIDER_SETUP.md) and [the goal-alignment audit](docs/GOAL_AUDIT_2026-11-30.md).
