<div align="center">

<img src="frontend/public/assets/verixa-logo.png" alt="Verixa" width="96" />

# Verixa

### The agentic AI quality engineer that tests every pull request, and never files a ticket without proof.

Verixa watches your GitHub pull requests, scores their risk, runs your Playwright and Postman tests on staging,
explains each real bug with cited evidence, and drafts a Jira ticket that a person approves.

**Built with [Kiro](https://kiro.dev)** · Google ADK · FastAPI · React + TypeScript · PostgreSQL · Playwright · Newman

[Watch the pitch](#-watch-the-pitch) · [How it works](#-how-it-works) · [Built with Kiro](#-built-with-kiro) ·
[Quick start](#-quick-start) · [Try it on a real pull request](#-try-it-on-a-real-pull-request)

</div>

---

## 🎬 Watch the pitch

<div align="center">

<video src="https://github.com/farheenimam/Verixa/raw/main/docs/media/verixa-pitch.mp4" controls width="760"></video>

**[▶ Watch the Verixa pitch video](docs/media/verixa-pitch.mp4)**

</div>

---

## 📸 Verixa in action

<table>
<tr>
<td width="50%"><img src="docs/media/pull-requests.png" alt="A pull request scored High, with the reasons, the agent's reasoning and its last test run" /></td>
<td width="50%"><img src="docs/media/jira-sync.png" alt="Ticket drafts with every claim citing its evidence, one filed in Jira and one waiting for approval" /></td>
</tr>
<tr>
<td><b>Risk, with its reasons.</b> Every pull request is scored High, Medium or Low by rules in code, and the reasons are
listed. The agent explains the risk and suggests what to test; Run Now shows the last run.</td>
<td><b>Tickets that cite their evidence.</b> Each real bug gets a likely cause where every claim points at a log line
(<code>error:1</code>, <code>network:8</code>). Nothing reaches Jira until a person approves it.</td>
</tr>
<tr>
<td><img src="docs/media/test-runs.png" alt="Test results: two real bugs, the rest passed, with evidence files per test" /></td>
<td><img src="docs/media/risk-overview.png" alt="The Overview: analyses per day, the four agents, and the share of High, Medium and Low pull requests" /></td>
</tr>
<tr>
<td><b>Real bugs, not noise.</b> UI and API tests run together on staging. Failures are classified; a timeout runs once
more, and each test keeps its screenshots, trace and logs.</td>
<td><b>The whole picture.</b> Analyses per day, the four agents, and how risk is spread across the repository's pull
requests.</td>
</tr>
</table>

<sub>Screenshots of the real app on demo data, regenerated with <code>python scripts/readme_screenshots.py</code>.</sub>

---

## The problem

Every pull request is a question QA has to answer before it merges: *what could this break, and does it?*

- **Testing everything on every change is slow**, and testing too little lets regressions reach users.
- **A failing test is not a bug report.** Someone still has to tell a real bug from a slow page, an undeployed
  feature or a flaky network call, then gather screenshots, logs and traces by hand.
- **AI that writes bug reports invents things.** A ticket that cites a log line that does not exist wastes a
  developer's morning and costs the team's trust in the tool.

## The solution

Verixa is a team of AI agents with a manager that checks their work, and human gates where nothing moves until a
person says so.

| | What Verixa does | Why you can trust it |
|---|---|---|
| **Risk** | Scores every pull request **High, Medium or Low** the moment GitHub delivers it | The label comes from **rules in code**, never from a model. Models can only *raise* it, never lower it |
| **Test** | Runs your Playwright UI tests and Postman API tests on staging when you press **Run Now**, choosing them by risk | High risk runs the **full regression suite**; Low and Medium run the tests about what changed, and **everything** when nothing matches. Staging on another commit gives **deployment pending**, never a false failure |
| **Classify** | Sorts every failure into **real bug** or **timeout** | Rules first, each citing its evidence line. A timeout runs **once more**: passing again is a glitch, not a bug |
| **Explain** | Writes the likely root cause of each real bug | **Every claim cites a log line** that exists. A second model checks the claims; disagreement goes to a person |
| **Report** | Drafts a Jira ticket for each real bug | Secrets and personal data are removed first. **Nothing is filed until you approve it** |

---

## 🧭 How it works

```mermaid
flowchart LR
    PR[GitHub pull request] -->|signed webhook| AN[Analysis Agent<br/>risk High / Medium / Low]
    AN --> M1{Manager<br/>validates}
    M1 -->|retry with feedback, max 3| AN
    M1 --> G1([Gate 1: you press Run Now])
    G1 --> TA[Test Agent<br/>Playwright + Newman on staging]
    TA --> CL[Classify failures<br/>real bug / timeout / pending]
    CL --> EV[Evidence bundle<br/>trimmed, cited, secrets removed]
    EV --> RA[Report Agent<br/>root cause, every claim cited]
    RA --> M2{Judgment check<br/>2 model runs}
    M2 --> TK[Ticket Agent<br/>Jira draft]
    TK --> G3([Gate 3: you approve or reject])
    G3 -->|approved| JIRA[(Jira)]
```

**The Manager pattern.** Every worker's answer is checked in plain code against a strict schema. A rejected answer
goes back with the problem as feedback, at most 3 times, then to a person. A claim is judged by two independent
model runs: both yes passes, both no retries, a split goes to a person. A check that could not run never passes
silently.

**Human gates.** Three are live: Run Now (tests run only after a press), approving the tests the agent drafts for
coverage gaps (nothing joins the Test Library without it), and ticket approval (nothing reaches Jira until you approve
it). Each decision is recorded with who made it and for which commit.

---

## ✨ What you see

| Screen | What it shows |
|---|---|
| **Risk Analysis** | Every pull request with its risk, the reasons behind it, the agent's explanation and suggested test areas |
| **Live runs and logs** | Each agent step as it happens, the rule checks, and the Manager's decision |
| **Dependency graph** | The changed files, their risk, and the imports between them |
| **Test Runs** | Each Run Now press: results, screenshots, console and network logs (secrets hidden), Playwright traces |
| **Test Runs → Drafted tests** | Tests the agent drafted for areas no test covers, waiting for you to approve or reject |
| **Test Runs → Tickets** | Ticket drafts with their cited claims, waiting for you to approve and file, or reject |
| **Agent Workflow** | The pipeline of each pull request, drawn from the recorded agent events |
| **Test Library** | Upload Playwright specs and Postman collections, checked and previewed before anything is saved |

---

## 🤖 Built with Kiro

Verixa is developed in the [Kiro](https://kiro.dev) IDE. The Kiro configuration is committed in
[`.kiro/`](.kiro), and it does more than help write code: **it enforces how the team works.**

### Steering: the rules Kiro follows on every task

| File | What it makes Kiro do |
|---|---|
| [`.kiro/steering/project.md`](.kiro/steering/project.md) | Follow the backlog in order; never stub an unfinished dependency; **no feature is finished without a script that proves it** |
| [`.kiro/steering/security.md`](.kiro/steering/security.md) | Never read `.env`; redact secrets before any model call; keep raw evidence on disk |
| [`.kiro/steering/conventions.md`](.kiro/steering/conventions.md) | Python and TypeScript conventions, git flow, file layout, docs |

### Hooks: rules Kiro cannot skip

| Hook | When | What it does |
|---|---|---|
| [`pre-edit-gate`](.kiro/hooks/pre-edit-gate.md) | Before every file edit | Runs [`dependency_gate.py`](.kiro/hooks/dependency_gate.py): **blocks the edit** unless the active task's dependencies are done and verified |
| [`post-edit-tracking-guard`](.kiro/hooks/post-edit-tracking-guard.md) | After `BACKLOG.md` changes | Runs [`tracking_guard.py`](.kiro/hooks/tracking_guard.py): **blocks a task marked DONE** without a passing verification |
| [`session-start`](.kiro/hooks/session-start.md) | Every session | Runs [`version_status.py`](.kiro/hooks/version_status.py): prints progress toward v1.0 and announces milestones |

### Custom agents: specialists Kiro hands work to

| Agent | Job |
|---|---|
| [`verifier`](.kiro/agents/verifier.md) | Writes and runs `scripts/verify/T-xxx` scripts that assert every acceptance criterion, plus a negative case |
| [`test-writer`](.kiro/agents/test-writer.md) | Writes unit tests, Playwright specs and agent eval cases |
| [`code-reviewer`](.kiro/agents/code-reviewer.md) | Reviews each diff before a pull request is opened |
| [`prompt-engineer`](.kiro/agents/prompt-engineer.md) | Designs and tunes the agents' prompts and answer schemas |

### MCP

[`.kiro/settings/mcp.json`](.kiro/settings/mcp.json) connects Kiro to the **Playwright MCP server**, giving it a real
browser to open and check the dashboard.

### Proof, not claims

Every task has a verification script in [`scripts/verify/`](scripts/verify), run only through
`scripts/verify/run.py`. The runner writes a log and a PASS or FAIL row with the log's SHA-256 into
[`docs/VERIFICATION.md`](docs/VERIFICATION.md), so a result cannot be edited by hand. The full record of what was
built with Kiro, task by task, is in [`docs/BUILT_WITH_KIRO.md`](docs/BUILT_WITH_KIRO.md).

---

## 📁 Repository structure

```
Verixa/
├── .kiro/                     # Kiro: steering, hooks, custom agents, MCP (see "Built with Kiro")
│   ├── steering/              #   project rules, security rules, conventions
│   ├── hooks/                 #   dependency gate, tracking guard, version status
│   ├── agents/                #   verifier, test-writer, code-reviewer, prompt-engineer
│   └── settings/mcp.json      #   Playwright MCP server
│
├── agents/                    # The AI agents (Google ADK)
│   ├── manager.py             #   validates every worker answer, retries with feedback, escalates
│   ├── analysis.py            #   Analysis Agent: risk of a pull request
│   ├── risk_rules.py          #   the rules that decide the label (no model)
│   ├── code_impact.py         #   what a change breaks: removed names still used, files that stop parsing
│   ├── report.py              #   Report Agent: root cause with cited evidence
│   ├── ticket.py              #   Ticket Agent: Jira-ready draft
│   ├── judgment.py            #   two-run judgment check on every claim
│   └── redact.py              #   removes secrets and personal data before any model call
│
├── backend/                   # FastAPI: API, webhooks, test runners, database
│   ├── playwright_runner.py   #   UI tests on staging, with screenshots, traces, logs
│   ├── newman_runner.py       #   API tests from a Postman collection
│   ├── deployment_check.py    #   is staging on this pull request's commit?
│   ├── failure_classifier.py  #   real bug or timeout, rules first
│   ├── timeout_retry.py       #   a timed-out test runs once more
│   ├── evidence_bundle.py     #   one trimmed, cited, secret-free bundle per real bug
│   ├── ticket_service.py      #   drafts after a run; gate 3 approve and reject
│   ├── jira_client.py         #   files approved tickets to Jira
│   └── llm/config.yaml        #   the model chain of every task, with fallbacks
│
├── frontend/                  # React + TypeScript dashboard (Vite)
├── tests/                     # 683 unit and integration tests; tests/e2e: Playwright browser tests
├── scripts/verify/            # one verification script per task, run by scripts/verify/run.py
├── staging/                   # the Demo Shop staging app and its tests
└── docs/                      # architecture, decisions, backlog, status, verification record
```

---

## 🚀 Quick start

**Needs:** Python 3.11+, Node 20+, a PostgreSQL database (Neon or `docker compose up`), and a Groq or OpenRouter
API key for the agents' explanations. The risk label itself needs no key.

```bash
git clone https://github.com/farheenimam/Verixa.git
cd Verixa

python -m venv .venv
.venv\Scripts\pip install -r requirements.txt       # macOS / Linux: .venv/bin/pip
cp .env.example .env                                # then fill it in: see docs/SETUP.md

cd frontend && npm ci && npm run build && cd ..
cd tests/e2e && npm ci && npx playwright install chromium && cd ../..

.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. GitHub and Jira sign-in need a public address (for example ngrok), set as `PUBLIC_URL`
in `.env`. Full setup, including the GitHub OAuth App and Jira, is in [`docs/SETUP.md`](docs/SETUP.md).

### Verify everything

```bash
python -m ruff check .                              # lint
python -m mypy                                      # types
python -m unittest discover -s tests -t .           # 683 tests, on SQLite, no secrets needed
python scripts/verify/run.py T-044                  # one task's full verification, against real staging
```

The same checks run in GitHub Actions on every pull request ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

---

## 🧪 Try it on a real pull request

The **[Verixa Demo Shop](https://github.com/Arisha004/verixa-demo-shop)** is a small shop built to be tested, with
Playwright and Postman tests and bugs you can switch on.

1. In Verixa, **Integrations**: connect the Demo Shop repository and a Jira project. Verixa adds the webhook.
2. **Test Library**: upload the Demo Shop's `tests/playwright/*.spec.ts` and `tests/postman/*.json`.
3. Open a pull request on the Demo Shop. It appears in **Risk Analysis** with its risk and the reasons.
4. Check out the pull request's branch, start staging with `run_staging.bat`, and press **Run Now**.
5. Switch on the known bugs (`set SHOP_BUGS=cart_total,checkout_500`) to watch Verixa catch them: each real bug gets
   a cited root cause and a ticket draft under **Test Runs → Tickets**.

---

## 🏆 Hackathon alignment

| Criterion | How Verixa meets it |
|---|---|
| **Use of Kiro** | Steering, hooks, custom agents and MCP all committed in `.kiro/`. Hooks enforce task order and block unverified "done" |
| **Completeness** | Pull request to Jira ticket, end to end: webhook, risk, tests on staging, classification, evidence, root cause, approval, filing |
| **Accuracy** | Rules decide labels and classifications; models only explain, and every claim they make is cited and judged twice |
| **Safety** | Human gates before tests run and before tickets are filed; production addresses refused; secrets and personal data removed before any model or ticket sees them |
| **Proof** | 683 automated tests, a verification script per task, and a tamper-evident verification record |

---

## 🗺 Roadmap

| Status | Feature |
|---|---|
| ✅ Live | Risk scoring, Run Now, Playwright and Postman runs, failure classification, timeout retry, evidence, root cause, ticket drafts, Jira filing |
| ✅ Live | Risk-based test selection: the full regression suite for High, only the matching spec files for Low and Medium, everything when nothing matches |
| ✅ Live | Coverage gaps: the missing tests are drafted, compiled, and approved by a person before they join the Test Library |
| ✅ Live | Accuracy eval sets for the Analysis, Test and Report Agents |
| 🔭 Later | QA memory (similar past failures), suggested fixes, regression comparison across pull requests |

---

## 👥 Team

| Member | Role |
|---|---|
| **Farheen Imam** | Agents and AI: Manager, Analysis, Report and Ticket Agents, model routing, redaction |
| **Arisha Mumtaz** | QA and platform: test runners, classification, evidence, dashboard, integrations |

SZABIST University, Karachi · Supervisor: Asim Riaz

---

<div align="center">

**Verixa** · every claim cited · every ticket approved

</div>
