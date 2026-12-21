# Live demo, 8 minutes
For showing Verixa to investors or a first customer. The recorded version is made by `demo/` (see demo/README.md).

## Ten minutes before
1. In Git Bash, in `demo/`: `bash up.sh`. It starts the app on port 8050 with the sample company Fernway, its shop with two known bugs, and
   a stand-in for Jira. No keys or internet needed. Restart it before every demo.
2. Open http://localhost:8050, sign in as `maya@fernway.test` / `Verixa-Demo-2026`, zoom the browser to 110%.
3. Keep the recorded video open in another tab, in case something fails.

## The story
| Min | Screen | Show | Say |
|---|---|---|---|
| 0 | Landing page | The headline | "Every pull request asks one question: is this safe to ship? Today a tester answers it by hand, in four tools." |
| 1 | Integrations, Test Library | Connected repository; import the files in `staging/startup/tests` | "You bring the tests you already have." |
| 2 | Risk Analysis > Pull Requests | Open a High risk one and its reasons | "Rules you can check set the label. The AI explains it. We never hide how the score is made." |
| 3 | Test Runs | Type the number, press **Run Now** | "This is the first of three human gates. Nothing runs without you." |
| 4 | Dependency graph, Overview | While the tests run (about 3 minutes) | "Meanwhile: what the change touches, and risk across the team." |
| 6 | Results and evidence | The WELCOME10 failure, expected against received, the trace | "Real bugs, with the proof attached." |
| 7 | Drafted tests, Tickets | Approve a draft, then **Approve and file in Jira** | "It writes the missing test and the ticket. You decide." |
| 8 | Agent Workflow | The finished path | "From pull request to ticket, with three approvals." |

## Be exact about what is real
Say it before they ask: the app, the rules, the test runs, the bugs found and the evidence are real and happen live. The company, GitHub's
answers, the AI's sentences and the Jira server are samples on this computer.

## Likely questions
| Question | Honest answer |
|---|---|
| How accurate is it? | On our sample shop every result matches plain Playwright and Newman: with no bugs, with each known bug and with all four. Anyone can repeat it: `python scripts/verify/T-054.py`. It is one app, so a customer pilot is the next proof |
| Does our code go to an AI company? | Parts of the change and of the logs do, with secrets removed. The customer chooses the provider |
| Can it break production? | Addresses that do not look like staging are refused |
| What is not finished? | A separate sandbox for uploaded tests, shared team workspaces, and helper files for specs |
