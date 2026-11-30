# KIEMAEN 2.0

An independent KIEMAEN replica and early multi-provider orchestration runtime. The original `peterkiman05/kiemaen-ai` repository and Render service are not modified by this project.

## Live deployment
- App: https://kiemaen-2-0-2.onrender.com
- Render service: `Kiemaen-2.0-2`
- Source: main branch

## Current functionality
- Existing Kiemaen chat, account/session, validated image/document inputs and Android companion foundation.
- Groq-backed primary chat.
- OpenAI, Gemini and Anthropic **API** task consultation, including parallel responses.
- Chat task commands: `DELEGATE:`, `AI_TASK_STATUS:`, `VERIFY_AI_TASK:`.

## Important limitations
This is not yet a fully autonomous production agent. Provider APIs generate work products; they are not automatically connected to consumer ChatGPT/Gemini apps or authorized GitHub, browser, deployment or phone action tools. Task persistence/worker durability, external action receipts, a sandbox, and full verification are still being built. Current task SQLite may be lost on Render restart/deploy.

See [the setup and architecture guide](docs/MULTI_PROVIDER_SETUP.md) and [the goal-alignment audit](docs/GOAL_AUDIT_2026-11-30.md).
