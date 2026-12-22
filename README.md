<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design/logo/lockup-dark.png">
  <img src="design/logo/lockup-light.png" alt="H.E.X Mind" width="340">
</picture>

### Your AI software team, on your own computer.

Describe an idea. A PM plans it, engineers build it, QA and security check it in a sandbox,<br>
and you review the result before a single file of yours changes.

![License: MIT](https://img.shields.io/badge/license-MIT-0a0a0a?labelColor=3a3a3a)
![Platforms](https://img.shields.io/badge/runs%20on-macOS%20·%20Windows%20·%20Linux-0a0a0a?labelColor=3a3a3a)
![LangGraph](https://img.shields.io/badge/agents-LangGraph-0a0a0a?labelColor=3a3a3a)
![MCP](https://img.shields.io/badge/tools-MCP-0a0a0a?labelColor=3a3a3a)
![SQLite](https://img.shields.io/badge/database-SQLite-0a0a0a?labelColor=3a3a3a)

[What it does](#what-it-does) · [A look around](#a-look-around) · [Install](#install) · [First mission](#your-first-mission) · [How it runs](#where-does-the-code-run) · [Architecture](#architecture) · [Agents](#the-agent-team) · [Scope and safety](#agentic-scope-and-safety) · [Compared](#how-it-compares) · [Status](#status-and-future-scope)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.webp">
  <img src="docs/images/hero-light.webp" alt="H.E.X Mind with a project open: file explorer, Monaco editor and the agent chat, where the user asked what a function does and got an answer with the code and the tests it is covered by" width="900">
</picture>

<sub>A project open in H.E.X Mind (dark and light themes follow your system). The chat answer is a real reply from a free Groq model, with the files it used.</sub>

</div>

---

## What it does

Most AI coding tools are one agent doing everything: planning, writing, and grading its own work. H.E.X Mind is a **team**. Each member has one job, its own model, its own skills, and nobody marks their own homework.

| You say | What happens |
|---|---|
| *"Build a Streamlit calculator with tests."* | The **PM** asks what it needs, then splits the idea into milestones and features with a contract for each. |
| | **Engineers** (backend, frontend, data, designer, DevOps) build each feature in an isolated copy of your project. |
| | For each milestone, **QA** writes acceptance tests from the contract *before* its features are built; **Reviewer** and **Security** check the diff when the plan includes them. |
| | Every check (install, tests, acceptance) runs in a **Docker sandbox**. Results come from the sandbox and git, never from what an agent claims. |
| *"run it"* | H.E.X starts the app in the sandbox and posts a **localhost link** in the chat. A command-line program runs right in the chat: *"run 2 + 3"*. |
| *Apply* | Only now do your files change, in one commit you can revert. |

**Highlights**

- 🧠 **Any model, per team member.** OpenAI, Anthropic, Gemini, Groq, DeepSeek, Mistral, xAI, NVIDIA, OpenRouter, Ollama (local) or any OpenAI-compatible endpoint. **Auto** picks a model for each role from what *your* account can call, measured: free first, refused never, speed and rate limits shown.
- 🛡️ **Safe by default.** Agents work in a git worktree; generated code only runs in a hardened container; API keys never reach the sandbox, the UI, logs or git.
- 🔭 **Full observability.** A live team view (who is working on what, right now, from real events), the agent topology of each run, every model call with tokens, cost and latency, and a trace per run.
- 🧾 **A report for every mission.** Time spent working, waiting for you and paused; calls, tokens and cost per agent, feature and model; all from recorded data, with unknowns marked unknown. Download it as Markdown or add it to the project.
- 🗂️ **Project memory in plain text.** Agents read the project's own `AGENTS.md` (or `CLAUDE.md`) and a short memory H.E.X keeps per project: your answers to the PM's questions and lessons from failures the team fixed. You can read and edit it in **Settings**.
- 🧩 **Skills and plugins.** 29 built-in skills (SKILL.md), install more from GitHub (Claude and Codex skills work), and attach MCP servers per team member.
- 🖥️ **A finished desktop app.** True-black and light themes (a toggle in the top bar, or follow your system), Geist and Geist Mono, panels you resize by dragging their edges (double-click resets), a Monaco editor, command palette (<kbd>⌘K</kbd> / <kbd>Ctrl+K</kbd>), keyboard shortcuts, status bar, and a terminal into the project's sandbox.
- 📏 **Measured, not claimed.** A built-in evaluation harness (benchmark missions with hidden tests) to compare team setups and prompts. No results are published yet.

---

## A look around

<table>
<tr>
<td width="50%"><img src="docs/images/setup-dark.webp" alt="The first screen: Set up this computer lists Docker Desktop, Git and the sandbox images, with how to get each one, above the Get started steps"><br><sub><b>First start.</b> The app checks Docker Desktop, Git and the sandbox images and says what to do about each. Here Docker Desktop is installed but not running, so it offers to open it.</sub></td>
<td width="50%"><img src="docs/images/new-mission.webp" alt="The New mission form: what do you want built, an optional budget, how the team shares work, and optional web research"><br><sub><b>New mission.</b> Describe the idea; set a budget, how the team shares work, and whether researchers may search the web.</sub></td>
</tr>
<tr>
<td><img src="docs/images/agents.webp" alt="The PM / Tech Lead persona: name, instructions and the skills it is given"><br><sub><b>Agents and skills.</b> Every team member's instructions, skills, plugins and model are editable. You can add your own.</sub></td>
<td><img src="docs/images/skills.webp" alt="The Skills view listing the built-in skills, with the coding-standards skill open"><br><sub><b>Skills.</b> 29 built-in skills, shown in full before any agent loads one. Add more from GitHub.</sub></td>
</tr>
<tr>
<td><img src="docs/images/palette.webp" alt="The command palette listing project actions, chat actions and views with their shortcuts"><br><sub><b>Command palette.</b> Every view, action and recent project, one keystroke away.</sub></td>
<td><img src="docs/images/setup-light.webp" alt="The same first screen in the light theme"><br><sub><b>Light theme.</b> The same screen in light. Switch from the top bar, <b>Settings → Appearance</b> or the palette.</sub></td>
</tr>
</table>

### From a real mission

These four screens come from real missions on free models, captured before the redesign, so they show the earlier blue theme. The screens and what they show are the same.

<table>
<tr>
<td width="50%"><img src="docs/images/next-steps.webp" alt="A finished mission: applied changes, Next steps to prepare the project for GitHub, publish it and deploy it, and the team cards"><br><sub><b>Mission screen.</b> Review, apply or revert; then Next steps: prepare the repository, publish to GitHub, and advice on deploying.</sub></td>
<td width="50%"><img src="docs/images/overview.webp" alt="Observability overview: every step of the run as a plain sentence with who did it"><br><sub><b>Live team view.</b> Who did what and when, from recorded events only. Developer tabs are one switch away.</sub></td>
</tr>
<tr>
<td><img src="docs/images/mission.webp" alt="A mission that applied its changes: cost, tokens, the branch, live output and the progress log"><br><sub><b>Mission control.</b> Cost, tokens, the branch, live output from the agents and the progress log, then Review changes, Revert or Discard.</sub></td>
<td><img src="docs/images/topology.webp" alt="The agent topology of a run"><br><sub><b>Agent topology.</b> Which agents ran, who handed work to whom, and how it ended.</sub></td>
</tr>
</table>

---

## Install

### From source

You need four free tools:

| Tool | Why | Get it |
|---|---|---|
| **Node.js 22.12+** | the desktop app | [nodejs.org](https://nodejs.org) |
| **Git** | agents work in a git copy of your project | [git-scm.com](https://git-scm.com/downloads) |
| **uv** | runs the Python backend | [docs.astral.sh/uv](https://docs.astral.sh/uv/getting-started/installation/) |
| **Docker Desktop** (running) | the sandbox | [docker.com](https://www.docker.com/products/docker-desktop/) |

Then:

```bash
git clone https://github.com/shreytiwari09/HEX-MIND.git
cd HEX-MIND
npm run setup     # checks the tools, creates .env with a fresh token, installs, pulls the sandbox images
npm start         # opens the app, which starts its own backend
```

`npm run setup` is safe to run again. It never overwrites your `.env` and never prints a secret. There is no database to set up: the backend creates and migrates its SQLite file when it starts.

**Add a model.** In the app: **Models & Keys → Connections**. Free keys from [Groq](https://console.groq.com) or [Google AI Studio](https://aistudio.google.com) are enough to start, though free plans have small limits that a long mission can reach; [Ollama](https://ollama.com) runs models on your own computer. Then open **Team models**, and under **Auto assignment** press **Apply**. Keys added here are stored in your operating system's key store, never in the repository.

### The installer

The installer holds everything H.E.X needs to run: the desktop app, its Python backend and the Python it runs on. Two things it does not hold, and you need both: **Docker Desktop** (running), for the sandbox where generated code runs, and **Git**, because agents work in a git copy of your project. Install them yourself; the first screen of the app, **Set up this computer**, shows what is missing, links to each download (or, if Docker Desktop is installed but not running, opens it for you) and checks again every few seconds.

**Getting it.** After each change to `main`, GitHub builds new installers and posts them on the [Releases page](https://github.com/shreytiwari09/HEX-MIND/releases/latest): `.dmg` for Macs with Apple Silicon and `.exe` for Windows. These builds are automatic: **the Windows one is untested**, and on Apple Silicon only a build made by hand has been tried. There is no Intel Mac installer yet; use [From source](#from-source) there. If the page is empty, no build has succeeded yet: use [From source](#from-source). The app does not update itself, so to update, download the newest installer and install it over the old one. Your data is kept.

**First launch.** The builds are not signed with a paid certificate, so the system asks you to confirm once:

- **macOS:** drag the app to **Applications**, then right-click it → **Open**, or use **System Settings → Privacy & Security → Open Anyway**. If macOS still refuses, run `xattr -dr com.apple.quarantine "/Applications/H.E.X Mind.app"` in Terminal.
- **Windows:** on the SmartScreen warning, **More info → Run anyway**.

The app starts its own backend on a random local port with a new access token each launch, and stops it when you quit. If the backend does not start, the app shows why, the end of its log, and a **Restart** button. Your data stays in `~/Library/Application Support/H.E.X Mind` on macOS (`%APPDATA%\H.E.X Mind` on Windows): the database (`data/hexmind.db`), the team's working copies, and `logs/backend.log`.

## Your first mission

1. **Open a folder** (<kbd>⌘O</kbd>): an empty one for a new app, or an existing project.
2. **Missions → New mission.** Describe the idea in a few sentences. The PM may ask a question or two.
3. **Watch.** Progress appears in the mission screen and in its own chat conversation.
4. **Try it before you keep it.** When the mission ends, a web app starts automatically and its link appears in chat. Say *"run it"* any time, *"run 12 / 4"* for a command-line program, or *"open terminal"* for a shell in the sandbox.
5. **Read the report.** When the mission ends, the chat says *Report ready* and the mission screen's **Report** tab shows the time, calls, tokens and cost per agent, feature and model, with **Download .md**.
6. **Review changes → Apply** (or Discard). Applied work is one commit; **Revert** undoes it. Tick *Add the report to the project* to include it as `HEX-REPORT.md`. The team's working copy is deleted once you apply.
7. **Next steps** (on the mission screen): **Prepare for GitHub** adds `.env.example`, a CI workflow that runs your tests on every push, Dependabot and deploy notes; **Publish** creates a private GitHub repository with your own `gh` login (H.E.X never sees a GitHub token) and pushes it.

**Making the window yours.** Drag the edge of the sidebar, the chat panel or the bottom panel to resize it; double-click an edge to reset it. <kbd>⌘B</kbd> hides the sidebar, <kbd>⌘J</kbd> the bottom panel and <kbd>⌘L</kbd> the chat. The sun/moon button in the top bar switches themes.

---

## Where does the code run?

**The app, backend, database and sandbox run on your computer.** There is no H.E.X server and no account. The models run wherever your provider runs them, or locally if you choose a local one.

```mermaid
flowchart LR
    subgraph PC["Your computer"]
        APP["H.E.X desktop app"] --> API["Backend<br/>(Python, localhost only)"]
        API --> DB[("Database<br/>one SQLite file")]
        API --> SB["Sandbox<br/>Docker containers"]
        SB --> COPY["Copy of your project<br/>(git worktree)"]
        COPY -. "only when you click Apply" .-> YOURS["Your project folder"]
    end
    API -- "prompts + your key, HTTPS" --> LLM["Model providers<br/>(OpenAI, Groq, Gemini…)<br/>or Ollama on your machine"]
```

- **Your code** stays on your disk. The agents edit a *copy*; your folder changes only when you apply.
- **Your prompts** (task, contracts, relevant file excerpts) go to the model provider *you* chose, with *your* key. With a local model (Ollama, LM Studio) they stay on your computer, and a project's privacy setting can restrict it to local models.
- **Other network use:** setup and installs download packages and container images; the app fetches a public model price catalog. Only when you use them: *Advanced research* (web search and page reading), installing skills from GitHub, publishing to GitHub, and plugins you allow to reach the network.
- **Generated code** runs only inside Docker containers: no root, no capabilities, read-only system, memory and process limits, only the project folder mounted, and no API keys. Tests run with no network; installs reach package registries only; apps you start and the sandbox terminal can use the internet.
- **Apps it builds** open at `http://localhost:<port>`: reachable from your browser, not from your network.

## Architecture

```mermaid
flowchart TB
    subgraph Desktop["Desktop app (Electron)"]
        UI["Editor · Explorer · Chat · Missions · Report"]
        OBS["Observability · Metrics · Experiments"]
        BM["Backend manager<br/>starts · watches · stops the backend"]
    end

    subgraph Backend["Backend (FastAPI, one local process)"]
        CHAT["Chat graph<br/>Ask / Edit / Auto · edit loop subgraph"]
        MG["Mission graph<br/>milestones · acceptance tests · validators<br/>build-a-feature subgraph"]
        AG["Agents (LangGraph)<br/>engineers · designer · DevOps · QA · researcher: tool loops<br/>PM · reviewer · security: structured calls"]
        NOTES["Project notes and memory<br/>AGENTS.md · decisions · lessons"]
        PR["ProviderRouter<br/>every model call · keys · fallbacks · cost"]
        AUTO["Auto assigner<br/>measured speed · limits · failures"]
        APPS["App runner · CLI runner · terminal"]
        TEL["Telemetry and reports<br/>events · spans · llm_calls · mission report"]
    end

    MCP["MCP workspace tools<br/>path guard · skills"]
    WT["Git worktree<br/>(copy of the project)"]
    SB["Docker sandbox<br/>install · test · acceptance · run"]
    DB[("SQLite (hexmind.db)<br/>missions · runs · events · calls · memory")]
    LLM["Model providers<br/>or a local model"]

    BM -- "port + token per launch" --> CHAT
    UI -- "REST + WebSocket, token" --> CHAT
    UI --> MG
    CHAT --> AG
    MG --> AG
    NOTES --> AG
    AG --> MCP --> WT
    MCP -- "checks by name" --> SB --> WT
    MG -- "verifies checks" --> SB
    AG --> PR
    AUTO --> PR
    PR --> LLM
    MG --> TEL
    AG --> TEL
    TEL --> DB
    NOTES --> DB
    OBS --> TEL
    APPS --> SB
```

- **One framework, one process.** Everything runs on **LangGraph** inside the backend process: the chat (router, then an answer, a question back, or an edit run whose code-and-review loop is a subgraph), the mission (a graph over milestones, with one subgraph that builds a feature attempt by attempt), and every agent. An agent that works on files is a tool loop: the model asks for tools, LangGraph runs them, until it answers. Graphs keep no checkpoint of their own: the database is the source of truth, so a paused or interrupted mission resumes from what it recorded. No agent calls a model directly: every call goes through `ProviderRouter`, which picks the connection, applies fallbacks and rate-limit cooldowns, and records tokens, cost and latency.
- **One database file.** SQLite (`hexmind.db` in the app's data folder), created and migrated when the backend starts. No database server.
- **MCP tools are how agents touch files.** Reads and writes are path-guarded to the worktree; checks run by *name* (`install`, `test`, `acceptance`) from the project's run contract, so an agent cannot run arbitrary commands on your machine.
- **Evidence over claims.** A feature is done when its checks pass in the sandbox; the changed files come from `git diff`, not from the agent's report.

### How a mission runs

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant PM
    participant Run as Mission graph
    participant QA
    participant Eng as Engineer
    participant SB as Sandbox
    participant Val as Validators

    You->>PM: idea
    PM-->>You: questions (if any), then the plan
    You->>Run: approve the plan
    loop each milestone
        Run->>QA: validation contract
        QA-->>Run: acceptance tests, written before the features
        loop each feature
            Run->>Eng: feature + contract (+ skills)
            Eng-->>Run: report
            Run->>SB: run the checks on what changed
            SB-->>Run: pass / fail with output
            Note over Run,Eng: on failure, retry with the findings (3 attempts, then it asks you)
        end
        Run->>Val: QA, code reviewer, security (those in the plan)
        Val-->>Run: verdicts and findings
    end
    Run-->>You: done · report · app link in chat · Review → Apply
```

### What the agents know about your project

- **Your project's own instructions.** If the project has an `AGENTS.md` (or else a `CLAUDE.md`) at its root, every agent prompt includes it (up to 8,000 characters), redacted and marked like any other text read from the project.
- **Project memory.** H.E.X writes short entries itself, from recorded facts and without a model call: a *decision* for each answer you gave the PM's questions, and a *lesson* for each feature that was turned down and then passed. The newest entries (up to 2,500 characters) go into every agent prompt. They are stored in the app's database, not in your project, and you can add, edit or delete them in **Settings** (*Memory for* your project).
- **Coding standards** are a built-in skill (`coding-standards`) the builders load when they need them.

---

## The agent team

| Member | Role | Skills it starts with | Writes code? |
|---|---|---|---|
| **PM / Tech Lead** | orchestrator | scoping interview, PRD writing, feature decomposition, API contracts, failure handling, escalation | plans and contracts only |
| **Researcher** | research | deep research, docs research (optional web search) | no |
| **Backend engineer** | worker | REST APIs, auth basics, backend testing | yes |
| **Frontend engineer** | worker | React UI, state and data fetching, frontend testing | yes |
| **Data engineer** | worker | relational schema design, migrations | yes |
| **Designer** | worker | UI/UX, accessibility, design tokens | yes (UI) |
| **DevOps (local)** | worker | run contract, Dockerfiles, project layout | yes (setup) |
| **QA engineer** | validator | acceptance testing | tests only |
| **Code reviewer** | validator | code review, contract conformance | no |
| **Security reviewer** | validator | security audit, secrets hygiene | no |

Every member is editable in **Agents**: instructions, skills, plugins (MCP servers), model and a per-mission budget. You can add your own personas.

## Agentic scope and safety

**What the agents can do**

- Read and write files **inside the mission's worktree** (a git copy of your project).
- Run the project's named checks (`install`, `build`, `test`, `acceptance`, `typecheck`, `lint`) **in the sandbox**.
- Load skills and call the MCP plugins you attached to them.
- Search the web, only the Researcher and only when you turn on *Advanced research*.

**What they cannot do**

- Touch your project folder (that takes your *Apply*), or any path outside the worktree.
- Run arbitrary shell commands on your computer, see your API keys, or reach the network from tests.
- Mark their own work done: completion is decided by sandbox results and validators.

**Where you stay in charge**

- Answering the PM's scoping questions, and approving its plan before the team builds.
- *Needs* the team raises (a missing key, a decision) wait for you.
- Review → Apply / Discard / Revert. Budgets per persona and per mission stop spending.

Third-party skills and plugins are treated as untrusted: they are scanned, shown before install, and run with the same limits.

---

## How it compares

A November 2026 survey of 17 tools ([full report with sources](research_notes/Agent%20coding%20tools%20gap%20analysis.md)):

| | H.E.X Mind | App builders (Lovable, Bolt, Replit, v0) | Cloud agents (Devin, Copilot agent, Cursor, OpenHands) | IDE / CLI agents (Claude Code, Cline, Aider, Kiro) |
|---|---|---|---|---|
| Fixed team of roles, model per role from any provider | ✅ | ❌ | ❌ | partly (subagents) |
| QA writes acceptance tests first; separate security review | ✅ | ❌ | ❌ | ❌ |
| Your files change only on approval; code runs in a sandbox | ✅ | hosted copy | branch / PR | varies |
| Per-call tokens, cost and latency | ✅ | credits | partly | partly |
| Runs locally, no account | ✅ | ❌ | ❌ | local; some need sign-in |
| Live preview pane, visual edits | ❌ (localhost link) | ✅ | partly | partly |
| One-click publish to a public URL | ❌ (pushes to GitHub) | ✅ | Cursor only | ❌ |
| Built-in database, sign-in, payments | ❌ | ✅ | ❌ | ❌ |

## Status and future scope

**Built:** phases P1 to P8 of the [PRD](PRD.md) (missions, team models with Auto, skills and plugins, observability, metrics, the evaluation harness), plus a live team view, a terminal into the project's sandbox, running web apps and command-line programs from chat, and one-click preparation and publishing to GitHub. Since then ([PRD](PRD.md) D89 to D94): one backend process with LangGraph agents and graphs (CrewAI and A2A removed), SQLite instead of PostgreSQL, project notes and memory instead of a vector database, an app that starts its own backend, an installer with Python bundled, and a report for every mission; then (D95) a new logo, true-black and light themes with Geist, drag-to-resize panels and a first-run setup checklist. The project has more than 1,200 backend tests and 445 desktop tests. Real missions ran end to end on free models before these changes (D65 to D77); a live mission from the installed app is the next check.

**Known limits today:** Docker Desktop is required for the sandbox, and missions need Git, which H.E.X offers to set up. Builds are unsigned (macOS: an ad-hoc signature only), so the first launch needs a confirmation. Only the macOS Apple Silicon installer has been tried; the Windows one is built automatically and untested, and there is no installer for Intel Macs or Linux. No experiment results exist yet, so there is no measurement showing that the team does better than a single agent. The single-agent comparison (E1) covers three of its six patterns, and E2, E3 and E6 cannot run yet; the routing labels for E6 were written by the assistant, not by people ([D85](PRD.md)).

### Future scope

Everything below is deliberately **not built yet**. Each item has a reason in the [PRD](PRD.md) and the research in [`research_notes/`](research_notes/).

| Area | Planned | Why it matters |
|---|---|---|
| **Publishing apps** | One-click deploy to a public URL (Streamlit Community Cloud, Vercel, Netlify, Cloud Run) after an explicit Publish step | Today H.E.X pushes to GitHub and explains deploying; the app builders in the [comparison](research_notes/Agent%20coding%20tools%20gap%20analysis.md) host the app |
| **Preview** | A live preview pane inside the app and click-to-change on it; image, screenshot and Figma input for the designer | The biggest visible gap for non-technical users |
| **Verification** | Browser tests by QA with screenshots as proof (Playwright); stuck-run detection with automatic replanning | Stronger proof that the app works |
| **Batteries included** | A database and sign-in that work without setting up accounts; payments; vetted starter templates | Today the user wires these up |
| **Workflow** | Plan approval as an editable spec; undo to a milestone; best-of-N attempts per feature; resume or fork a run from a checkpoint; later missions as pull requests | Finer control and safer iteration |
| **Observability** | One run view with tree, timeline and graph sharing a selection; a graph that lights the active agent from recorded events; a terminal panel inside the app | See [Live agent progress UX](research_notes/Live%20agent%20progress%20UX.md) |
| **Install** | Code signing for macOS and Windows; trying the installers on Windows, Intel Macs and Linux; auto-update; automatic Git setup; an opt-in "work directly in my folder" mode with the sandbox kept for running code | One download that just runs |
| **Evaluation** | Running E1, E4 and E5 and publishing the results; the scikit-learn baseline and experiment E6 (needs approval of the dependency and, ideally, a human check of the labels); experiments E2 and E3; an LLM judge | Measured, reproducible results |

---

## Development

```bash
npm run setup             # once: tools check, .env with a fresh token, dependencies, sandbox images
npm start                 # the desktop app from source; it starts and stops its own backend
npm run backend           # the backend only (reads .env for its port and token)
npm run dev:backend       # the backend only, restarting when its code changes (not during a live mission)
npm test                  # desktop + backend tests
npm run typecheck && npm run lint:backend
npm run package           # installer for this OS, with the backend and its Python bundled
```

To point the app at a backend you started yourself, set `HEXMIND_BACKEND_URL` and `HEXMIND_API_TOKEN` before `npm start`. `npm run package` builds the backend bundle first (`scripts/bundle-backend.mjs`: a relocatable Python 3.12 from uv, the locked dependencies and the backend code), checks it with `python -m app --check`, then builds the installer in `apps/desktop/release/`. The macOS app is signed ad hoc (no paid certificate); the Windows one is unsigned. A development run keeps its data apart from the installed app's (`H.E.X Mind (dev)`).

```
apps/desktop/    Electron main (window, app:// protocol, backend manager), preload (5 calls), React renderer
apps/backend/    FastAPI: orchestration and missions (LangGraph graphs), agents (LangGraph agents),
                 providers, router, mcp_server, sandbox, workspace, reports, catalog, telemetry,
                 evaluation, db (SQLite, migrated at startup); built-in skills in app/skills/builtin
design/logo/     logo, app icon and lockups (SVG + PNG)
scripts/         setup, start and the backend bundle for the installer
PRD.md           product requirements and every decision (§21)
```

Hard rules for contributors are in [CLAUDE.md](CLAUDE.md): LangGraph only, every model call through `ProviderRouter`, keys never leave the backend, generated code is untrusted.

## License

[MIT](LICENSE) © 2026 Shrey Tiwari
