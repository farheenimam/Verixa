<div align="center">

<img src="frontend/public/assets/verixa-logo.png" alt="Verixa logo" width="92" />

# Verixa Ship Check

### Is this work item ready to ship? Get the answer in Jira, with the reasons.

Verixa Ship Check is an Atlassian Forge app that joins the Teamwork Graph, Jira and real test results<br/>
into one decision: **SHIP**, **REVIEW** or **HOLD**.

![Atlassian Forge](https://img.shields.io/badge/Atlassian_Forge-0052CC?logo=atlassian&logoColor=white)
![Jira Cloud](https://img.shields.io/badge/Jira_Cloud-0052CC?logo=jira&logoColor=white)
![Teamwork Graph](https://img.shields.io/badge/Teamwork_Graph-0052CC?logo=atlassian&logoColor=white)
![Rovo](https://img.shields.io/badge/Rovo_Agent-5B45D6?logo=atlassian&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![Playwright](https://img.shields.io/badge/Playwright-2EAD33?logoColor=white)

[Judge walkthrough](#judge-walkthrough) · [How it works](#how-it-works) · [Security](#security-and-permissions) · [Run from source](#run-from-source)

<br/>

<img src="docs/media/hero.png" alt="Verixa Ship Check: is this ready to ship? SHIP, REVIEW or HOLD, on the Jira work item" width="100%" />

</div>

## The problem

Before every release, somebody asks: *"Is this ready?"* The answer is spread across tools. Blockers are in Jira, reviews
are on GitHub, test results are in a CI log, and the goal is in Atlassian Home. People collect it by hand, or they guess.

## The solution

Ship Check puts the answer on the Jira work item itself.

| Decision | When | Examples |
|---|---|---|
| 🟢 **SHIP** | Nothing stands in the way | Reviewed, tested on the latest commit, assigned, not blocked |
| 🟡 **REVIEW** | Something is missing, old or unknown | No approval, no test run, results older than 24 hours |
| 🔴 **HOLD** | A problem is known | An open blocker, a failed test, a reviewer who asked for changes |

Every reason comes with its next step. **What could not be read is never counted as good**, so missing data gives REVIEW,
never SHIP.

### Where you use it

| In Atlassian | What you get |
|---|---|
| **Jira work item panel** | The decision, its reasons, the linked pull requests and the goal. Press *Ship it* or *Hold it* to record your decision as a comment |
| **Jira project page** | All work in progress, sorted by what needs attention first, and the team across GitHub and Jira |
| **Rovo agent** | Ask "Is SHOP-12 ready to ship?" It runs the same check and only reads |

## Judge walkthrough

**[Install Verixa Ship Check in Jira](https://developer.atlassian.com/console/install/5a719bc3-24c0-4ba8-a804-336a8f933473?signature=AYABePitWHLgke80IDlmRuzmOAcAAAADAAdhd3Mta21zAEthcm46YXdzOmttczp1cy13ZXN0LTI6NzA5NTg3ODM1MjQzOmtleS83MDVlZDY3MC1mNTdjLTQxYjUtOWY5Yi1lM2YyZGNjMTQ2ZTcAuAECAQB4CxqLTo9l4lqXuFjNim1xJM%2Bp%2F3TVP9xHS2BrU5DRRucB4P9ZpBLFNcLiLGlapEW0TwAAAH4wfAYJKoZIhvcNAQcGoG8wbQIBADBoBgkqhkiG9w0BBwEwHgYJYIZIAWUDBAEuMBEEDGUS6GMRfk%2BqHs%2BvzgIBEIA7TDnIX%2FCBqyN4f9k1S5fIy%2FteEn%2Bai1Obmloy1SCawqiIAuG9IVjEDNGVBlrN%2Bs4alquUJW55rhXqAx0AB2F3cy1rbXMAS2Fybjphd3M6a21zOmV1LXdlc3QtMTo3MDk1ODc4MzUyNDM6a2V5LzQ2MzBjZTZiLTAwYzMtNGRlMi04NzdiLTYyN2UyMDYwZTVjYwC4AQICAHi9bVMAkme4qVQX1fQHo6ePw3H40A7cGfz7yrmSfBWMXgFbQfcQ9oZuqYZgCIabLVsUAAAAfjB8BgkqhkiG9w0BBwagbzBtAgEAMGgGCSqGSIb3DQEHATAeBglghkgBZQMEAS4wEQQM7jwP29S1XvuI6fWSAgEQgDuugAXCEmEIRzDCXNwzOZKSkCXWDDSziEd8QUmzNegpP26kCWOIu9jan6m%2FrX6XQihRNqMx1mKEp%2FsvmAAHYXdzLWttcwBLYXJuOmF3czprbXM6dXMtZWFzdC0xOjcwOTU4NzgzNTI0MzprZXkvNmMxMjBiYTAtNGNkNS00OTg1LWI4MmUtNDBhMDQ5NTJjYzU3ALgBAgIAeDYASx0XCjkny4iLV6vz%2BKtEGSGT6kdt0QRpkn6D%2FlVEAWGcOpwxP1hR9FM58heQe1EAAAB%2BMHwGCSqGSIb3DQEHBqBvMG0CAQAwaAYJKoZIhvcNAQcBMB4GCWCGSAFlAwQBLjARBAwB5ecIiWf7%2BLHDzCoCARCAO7Ay0FRxBsPimhGhW6A1Or%2BZRQjIjxW6yU7x83Qy6KA3wPapNPgr0CXQa5HoDHX2YTv%2FY8XlasZCeVv4AgAAAAAMAAAQAAAAAAAAAAAAAAAAAPL%2FXUwRyijpd6pGAjeLBfD%2F%2F%2F%2F%2FAAAAAQAAAAAAAAAAAAAAAQAAADJSlv2B6pBORE%2BMgVzvyFStWgNx8bOJ4PUNw10jgmUy7xKgKR6N9RzhkHFweymIjlfCgEYvEPsUr%2Bc9QTyqsTSdhJg%3D&product=jira)**

You need a Jira Cloud site where you are an administrator. Use the link above, or
[deploy from source](#deploy-the-forge-app). An organization administrator may have to approve the Teamwork Graph permissions.

| Step | Do this | You should see |
|:-:|---|---|
| 1 | Open an *In Progress* work item, then **Verixa Ship Check** | **REVIEW**, with what is missing and what to do |
| 2 | Link another open work item as *is blocked by*, then press **Check again** | **HOLD**, naming the blocker |
| 3 | Write a note and press **Hold it** | Your decision and the reasons, saved as a comment |
| 4 | Open **Verixa Ship Check** in the project sidebar | All work in progress, with HOLD first |
| 5 | Ask the **Verixa Ship Check** agent in Rovo: "Is this work item ready to ship?" | The same decision, in chat |

Steps 1 to 4 need only Jira. Step 5 needs Rovo on your site. **SHIP** also needs test results from the Verixa platform below:
see [the full path](forge/README.md#try-it).

## The platform behind it

Risk and test results come from **Verixa**, our AI quality engineer. It watches GitHub pull requests, scores their
risk, runs your tests on staging and drafts a Jira ticket for each real bug.

<table>
<tr>
<td width="50%"><img src="docs/media/pull-requests.png" alt="A pull request scored High, with the reasons for its label" /></td>
<td width="50%"><img src="docs/media/test-runs.png" alt="Test results with two real bugs and thirteen passed tests" /></td>
</tr>
<tr>
<td><b>Risk, with its reasons.</b> Rules in code score each pull request High, Medium or Low. The agent explains the risk and suggests what to test.</td>
<td><b>Real bugs, not noise.</b> Playwright and Postman tests run on staging. A timeout runs once more, and code that is not deployed yet is never called a failure.</td>
</tr>
<tr>
<td><img src="docs/media/jira-sync.png" alt="A ticket draft whose claims cite log lines" /></td>
<td><img src="docs/media/agent-workflow.png" alt="The agent workflow of one pull request, from webhook to Jira, with its human gates" /></td>
</tr>
<tr>
<td><b>Tickets that cite their evidence.</b> Each claim about the cause points at a log line, such as <code>network:8</code>.</td>
<td><b>Every step is visible.</b> See what each agent did, what the Manager checked, and where a person decides.</td>
</tr>
</table>

<sub>Screens of the real app with demo data.</sub>

It also has a **Jira Board** (Kanban or Scrum) that moves a task to Done only when its related tests pass, drafts tests for
code that no test covers, and gives each team member a role with permissions.

## How it works

```mermaid
flowchart LR
    GH[GitHub<br/>pull request] --> AN[Analysis Agent<br/>risk]
    AN --> G1([Person presses<br/>Run Now])
    G1 --> TA[Test Agent<br/>Playwright + Postman]
    TA --> RA[Report Agent<br/>cause + ticket draft]
    RA --> G2([Person approves<br/>the ticket])
    G2 --> JT[(Jira ticket)]
    TA -->|person sends results| P[(Jira project<br/>property)]
    P --> SC{Ship Check<br/>rules in code}
    TG[(Teamwork Graph<br/>PRs, reviews, goals)] --> SC
    J[(Jira<br/>blockers, assignee)] --> SC
    SC --> D[SHIP / REVIEW / HOLD]
```

- **Rules make the ship decision, not a model.** The same facts always give the same answer. See [`decide.js`](forge/src/decide.js).
- **A Manager checks every agent.** An answer that fails its checks goes back with the reason, at most 3 times, and then to a person.
- **The two parts are loosely joined.** Verixa writes its results to a Jira project property, so the Forge app never calls our server.

| Part | Built with |
|---|---|
| Forge app | Forge UI Kit, `jira:issuePanel`, `jira:projectPage`, `rovo:agent`, `action`, Teamwork Graph API |
| Agents | Google ADK, Groq or OpenRouter models with fallbacks |
| Platform | FastAPI, PostgreSQL, React, TypeScript |
| Tests | Playwright, Newman |

## Security and permissions

- **You see only what Jira lets you see.** The Forge app reads as the person who is looking.
- **The Forge app calls nothing outside Atlassian.** It has no external permissions.
- **Overruling is recorded.** Shipping against the check needs a written reason.
- **Verixa removes secrets first.** Keys, tokens and passwords are removed before a model or a ticket sees the text.
- **People stay in control.** Tests run only after a person presses Run Now. Tickets wait for approval, unless the project's
  admin connects the Jira Board with automatic filing on.

| Forge scope | Why it is needed |
|---|---|
| `read:jira-work` | Read the work item, its blockers and Verixa's results |
| `write:jira-work` | Save your *Ship it* or *Hold it* decision as a comment |
| `read:graph:issue:jira` | Start from the work item in the Teamwork Graph |
| `read:graph:pull-request:external` | Read linked pull requests and their reviews |
| `read:graph:goal:atlassian` | Show the goals the work supports |

More in [`docs/SECURITY.md`](docs/SECURITY.md).

## Quality

- **800+ automated tests**, with lint and type checks, set to run on every pull request in [CI](.github/workflows/ci.yml).
- **Measured rules.** On our 30 labelled pull requests, the risk rules first scored 86.7%. After we fixed what they missed,
  they score 96.7% on the same set. That is a regression score, not accuracy on unseen code. See the [eval log](docs/TESTING.md).
- **A record for each task.** Verification results are kept with their log's hash in [`docs/VERIFICATION.md`](docs/VERIFICATION.md).

### Known limits

- The project page checks the first 15 work items in progress, and each check reads up to 25 linked pull requests.
- Verixa's results reach Jira when a person presses **Send ship check to Jira**. After 24 hours they count as old.
- The Verixa platform is self-hosted. The Forge app works without it, but then it cannot say SHIP.

## Run from source

### Deploy the Forge app

Needs Node 22 and a Jira Cloud site where you are an administrator.

```bash
npm install -g @forge/cli
git clone https://github.com/farheenimam/Verixa.git
cd Verixa/forge
npm ci
npm test
forge login
forge register "Verixa Ship Check"    # your own copy: writes your app id into manifest.yml
forge lint
forge deploy -e production
forge install -e production --product jira
```

### Run the Verixa platform

Needs Python 3.11+, Node 20+, PostgreSQL, and a Groq or OpenRouter key for the written explanations.

```bash
# from the root of the repository
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      # macOS or Linux: .venv/bin/pip
cp .env.example .env                               # then fill it in

cd frontend && npm ci && npm run build && cd ..
cd tests/e2e && npm ci && npx playwright install chromium && cd ../..

.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) explains the GitHub and Jira setup. To try it on a real
repository, use the [Verixa Demo Shop](https://github.com/Arisha004/verixa-demo-shop), a small shop with bugs you can switch on.

<details>
<summary><b>Repository structure</b></summary>

```
Verixa/
├── forge/            Verixa Ship Check, the Forge app
│   ├── manifest.yml    modules and permissions
│   ├── src/decide.js   the SHIP, REVIEW and HOLD rules
│   └── src/context.js  reads Jira and the Teamwork Graph
├── agents/           Manager, Analysis, Report and Ticket agents
├── backend/          API, webhooks, test runners, database
├── frontend/         React dashboard
├── staging/          demo apps to test against
├── tests/            unit, integration and browser tests
└── docs/             architecture, security, decisions, test records
```

</details>

## What is next

- Remember similar past failures and show them next to a new one
- Suggest a fix for each real bug
- Compare test results across pull requests

## Team

| | Role |
|---|---|
| **Farheen Imam** | Agents and AI: Manager, Analysis and Report agents, model routing, redaction |
| **Arisha Mumtaz** | QA and platform: test runners, classification, evidence, dashboard, integrations |


