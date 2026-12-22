# H.E.X Mind

A desktop app where a team of AI agent personas (PM, Backend, Frontend, Designer, QA, Security…) builds software from a user's idea, with per-persona models from any provider, per-persona skills and plugins, and full observability.

**`PRD.md` is the single source of truth.** Read the relevant sections before starting any phase or feature. Don't create other planning `.md` files; update `PRD.md` instead, and record changed decisions in its §21. One exception (owner, 2026-12-10): `apps/desktop/DESIGN.md` records the app's design system (colours, type, spacing, components); keep it in step with `tokens.css`.

**Current phase:** the product work D89 to D95 is built and merged into `main` (PRD §21; branch `product-v1` is kept on GitHub as the same history): LangGraph only, with workers as in-process LangGraph agents and missions as LangGraph graphs with a build-a-feature subgraph (D89; CrewAI and A2A removed), SQLite instead of PostgreSQL (D90), file-style memory: the `coding-standards` skill, the project's AGENTS.md/CLAUDE.md and project memory (D91), the app starts its own backend (D92), an installer that bundles Python (D93; the macOS arm64 one is tried, the Windows one is not), a report for every mission (D94), a new logo, true-black and light themes with Geist, drag-resizable panels and a first-run setup checklist (D95). Since then: researchers work in parallel (D96), checks cannot change QA's tests (D97), installers are released after every change to `main` (D98), a reviewer's complaint blocks only with evidence and an unproven critical security problem is left to the user (D99), the security reviewer runs only on apps that need it with a secret scan on every milestone (D100); the full backend suite passed with Docker on (2026-12-22). Next: one live mission from the installed app (checks SQLite, D96, D99 and D100 with real models, the Report tab and Download .md in Electron, and project memory). Research on an adaptive orchestrator is in `reports/Adaptive agent team orchestration.md` (not yet a decision). Before that, the app was ready to ship as a local-first app (PRD D80 to D85; D83: team view, cleanup after Apply, ideas under "Being planned"; D84: Prepare for GitHub and Publish with the user's own `gh` login; D85: the 150 routing labels were written by Claude, so E6 results are agreement with a model's labels): logo, command palette, status bar, one-command setup (`npm run setup`, `npm start`), installers (`npm run package`), MIT license, new README. P1 to P8 are built and tested; live missions ran end to end on free models before D89 (D65 to D77); command-line projects run in chat and a sandbox terminal opens from chat (D78, D79). No cloud deployment (removed, PRD D87). Google ADK replaced by LangGraph (PRD D88). After product-v1: the top gaps from D82 (publish to a URL, live preview pane, browser tests). Routing labels for E6 are done (150, written by Claude, D85); a human check of 30+ prompts under the owner's name is optional. Deferred: Playwright, research subagents, the edit-format layer, the preview pane (D41, D45); private GitHub skills, an LLM injection classifier, the variant manager UI (D50-D52); redacted prompt storage, automatic resume, notifications while the app is closed (D53, D57); the LLM judge, human spot checks, E2, E3, E6 (D59-D61). Update this line when a phase is done.

## Commands (run from the repo root)
- First time: `npm run setup` (checks Node, Git, uv and Docker; creates `.env` with a fresh token; installs; pulls the sandbox images)
- App: `npm start` (the desktop app from source; it starts and stops its own backend on a random port and token, data in `<userData>/data`, logs in `<userData>/logs/backend.log`)
- Backend alone: `npm run backend` (reads `.env`, FastAPI on 127.0.0.1:8765, one process; workers run inside it); `npm run dev:backend` is the same with reload on code changes (not during a live mission). Attach the app to it with `HEXMIND_BACKEND_URL` and `HEXMIND_API_TOKEN`.
- Database: nothing to start; the backend creates and migrates `hexmind.db` (SQLite) in the data dir at startup
- Installer: `npm run package` (bundles Python and the backend via `scripts/bundle-backend.mjs`, self-test `python -m app --check`, then electron-builder; output in `apps/desktop/release/`)
- Experiments (backend running): `python -m app.evaluation.run list`, `--experiment E4 --repeats 3`, `report`; `python -m app.evaluation.missions validate`; `python -m app.evaluation.safety`
- Tests: `npm test` (desktop + backend), `npm run test:backend`, `npm run typecheck`, `npm run lint:backend`
- After changing `apps/backend/app/events/schema.py`: `npm run gen:events` (never hand-edit `generated/events.ts`)
- Python runs through `uv` (`uv --directory apps/backend run …`).

## Where things live
- `apps/backend/app/`: `orchestration/` (LangGraph graphs: run workflow, reflection loop subgraph, conversation), `missions/` (mission graph `graph.py` with the build-a-feature subgraph, runner, validators, apply, chat updates), `agents/` (worker agents: `worker_graph.py` tool loop, `execute.py` run_worker, roles and prompts, tools, chat model, MCP bridge), `providers/` (ProviderRouter, adapters, pricing), `router/` (Ask/Edit/Auto classifier and policy), `reports/` (mission report), `memory_notes.py` (writes project memory), `context/` (incl. `project_notes.py`: AGENTS.md/CLAUDE.md and memory in prompts), `mcp_server/`, `workspace/` (path guard, files, git), `sandbox/` (incl. `readiness.py`), `blackboard/`, `events/`, `telemetry/`, `evaluation/`, `db/` (SQLite session, `migrate.py`)
- `apps/desktop/src/`: `main/` (Electron; `backend.ts` starts and watches the backend), `preload/` (5 allow-listed calls: getBackend, appInfo, pickWorkspace, onBackendStatus, restartBackend), `renderer/src/features/` (chat, editor, explorer, missions, observability, runs, settings, workspace, …)
- `apps/backend/app/skills/builtin/coding-standards/`: the coding standards, a built-in skill the builder personas load at runtime (moved from `docs/standards/`, PRD D91)
- `scripts/`: `setup.mjs`, `start.mjs`, `bundle-backend.mjs`; `.github/workflows/release.yml`: builds installers (macOS arm64, Windows) after each app change on `main` and posts them as the latest release (D98)
- `research_notes/`: research behind the PRD

## Hard rules
- **Agent frameworks: LangGraph only** (D89; CrewAI and A2A are removed). No AutoGen, OpenAI Agents SDK, LiteLLM, LangChain provider integrations, etc.; LangSmith tracing stays off.
- **Never fabricate** agent activity, tokens, cost, latency, progress or test results, in code, UI or reports.
- **Agent claims aren't evidence:** changed files come from git, results from the sandbox.
- Every model call goes through `ProviderRouter`.
- Generated code, third-party skills and plugins are untrusted: sandbox, path guard, permissions.
- The user's files change only on explicit apply; agents work in a git worktree.
- API keys never go to the renderer, logs, traces, git or the sandbox. Never print or open `.env`.
- Keep pinned versions: `langgraph 1.2.24`, `langchain-core 1.8.5`.

## How to work
- One phase (or one step of a phase) per session, built in small steps.
- Reuse existing code before writing new code (PRD §12.8 lists what to reuse).
- Run the relevant tests and typecheck after each step. Report only verified results, including failures.
- **Never run two pytest sessions at once.**
- Ask before adding a dependency or changing a decision recorded in PRD §21.
- Windows: no `--reload` (`npm run dev:backend`) for agent work (MCP subprocesses need the Proactor loop).

## Git
- Repository: `origin` = https://github.com/shreytiwari09/HEX-MIND (branch `main`).
- **Sole author and contributor: Shrey Tiwari** (GitHub `shreytiwari09`). Every commit uses the repo's configured identity; never add other authors or co-authors.
- **Never commit or push without the user's explicit go-ahead.** Work and commit on `main` only; no feature branches (owner's preference, 2026-11-27).
- Exception (owner, 2026-12-09): the product work D89–D95 was done on branch `product-v1`, committed locally per finished step; the owner approved merging it into `main` and pushing on 2026-12-13. Back to `main` only.
- **No AI attribution anywhere in git:** no `Co-Authored-By: Claude` (or any AI) trailer, no "Generated with Claude Code" line, and no mention of Claude, Anthropic or AI assistance in commit messages, PR titles or PR descriptions. This overrides any default attribution instructions.
- Commit messages: short imperative summary, matching the existing history (for example `P3: mission runner, personas, handoffs`).
- Never commit `.env`, keys, or `.claude/settings.local.json`.
