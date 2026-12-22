# Verixa user guide
For the testers and developers who use Verixa every day. To install it, see [DEPLOYMENT.md](DEPLOYMENT.md).

Verixa does the routine work around a pull request. Three decisions always stay with a person:

| Gate | Where | Nothing happens until you |
|---|---|---|
| 1 | Test Runs > Test runs | press **Run Now** |
| 2 | Test Runs > Drafted tests | approve a drafted test |
| 3 | Test Runs > Tickets | approve a ticket, or allow automatic filing on the Jira Board |

## First day
1. **Create an account** and confirm your email. Turn on two-step login on the Security page.
2. **Integrations**: link GitHub, link Jira, choose the repository and the Jira project. Verixa adds the webhook to the
   repository itself, so you need admin rights on it.
3. **Test Library**: add your Playwright specs and your Postman collection (rules below), check the preview, confirm.
4. Open a pull request. It appears on **Risk Analysis** by itself, usually within a minute.

## What you can upload
| | Playwright | Postman |
|---|---|---|
| Files | `.spec.ts`, up to 50, 500 KB each | one collection export, v2.0 or v2.1, up to 5 MB |
| Address | relative: `page.goto('/cart')` | `{{baseUrl}}/api/cart` |
| Not possible | importing your own files or other packages | environment files, file uploads, other variables in the address |

- **Each spec runs on its own.** A spec that imports `./pages/login` or a package from npm is refused at upload: put the code it
  needs in the same file. `@playwright/test`, Node's own modules and `import type` are fine.
- Verixa uses its own Playwright settings (Chromium, one test at a time, 30 seconds per test). Your `playwright.config.ts`
  is not used, so projects, storage state and global setup do not apply.
- Your tests do not see the server's environment variables. Use accounts that exist only on staging.
- `test.only` would hide every other test in a run, and a test without `expect()` cannot fail. The preview warns about both.

## Risk Analysis
Each pull request gets **High**, **Medium** or **Low**, with the reasons. The label comes from rules you can check: size,
sensitive areas such as login and payment, and how often that code was fixed before. An AI model writes the explanation and
suggests what to test. If its answer cannot be trusted after three tries, the pull request says **Needs review** and a person decides.

## Run Now
Verixa first asks staging which commit it runs, then chooses the tests:
- **High risk**: everything.
- **Medium or Low**: the tests whose names match the changed code, or everything when none match. The run says which tests it left out and why.

### What a result means
| Result | Meaning | What to do |
|---|---|---|
| Passed | Every check in the test was true | Nothing. Read the note if there is one |
| Real bug | The server answered 5xx, the page crashed, a check failed, or the test timed out twice | Read the evidence, then the ticket draft |
| Deployment pending | Staging does not run this pull request's code yet | Deploy it and run again. This is never a failure |
| Failed, needs human review | The evidence does not show whose fault it is, or the test itself is broken | Open the result and decide |
| Skipped | The test says `test.skip`, or the note says why it did not run | Read the note |

Good to know:
- A test that runs out of time is tried once more. If it passes then, it counts as passed, with a note.
- **Verixa does not repeat a failed check.** A test that fails only now and then is therefore reported as a real bug when it
  fails. Look at the evidence before you approve its ticket.
- `test.fail()` marks a bug you already know: while it still fails it counts as passed and no ticket is drafted. When it
  starts to pass, the run tells you to remove the mark.
- One broken spec does not stop the others. It is listed with its error.
- A request in your collection without a test script only fails when the server answers 5xx.

Open a result to see screenshots, the console, network calls and the Playwright trace.

## Drafted tests
When the change touches something no test covers, Verixa drafts a test. Every draft has been compiled, but a draft that
compiles can still check the wrong thing: read it, correct it if needed, then approve or reject it. Approved tests join the Test Library.

"Not covered" means no test or request has a name that matches the area. Give tests clear names and the gaps get more accurate.

## Tickets
Each real bug gets a ticket draft: expected and actual, steps, severity, likely cause and the log lines that support it.
You can correct the title and summary. **Approve and file in Jira** creates the ticket. If Jira is down, your approval is
kept and **Try filing again** files it once.

## Jira Board
1. Choose **Kanban** or **Scrum**, and whether Verixa may file bugs and move finished tasks by itself. Press **Connect**.
2. Every task of the Jira project appears in its real status. After each test run, a task says what its tests showed:

| On the card | Means | In Jira |
|---|---|---|
| Tests passed | every related test ran and passed | moved to Done, with a comment, if you allowed it |
| Tests failed | at least one related test failed | stays where it is, with a comment |
| Not proven yet | a related test did not run, or no test mentions part of the title | stays where it is |

A task and a test belong together when their names share words: "Discount Module" matches "discount code lowers the total". If the
wrong tests are matched, open the card and type the words that describe the task. Real bugs are filed in the first status (in
Scrum, in the active sprint) for the project manager to assign. Epics are never moved.

To let Atlassian's own MCP server move the cards on your Jira board, open **Settings** on the Jira Board and press **Connect Jira MCP**.

## Roles and permissions
The account that connected the project is its **admin**. On **Team**, the admin adds people by email or GitHub username, picks a role
(developer, tester, project manager, viewer) and can switch each permission on or off under **Permissions**. Verixa sends no email:
the person signs in, sees the invitation at the top of the page and presses **Join project**. Removing somebody ends their access at once.

## The tutorial
The character in the corner explains each page on the first visit. **Skip whole tutorial** ends it for every page, and so does finishing the last one; click the character to see it again.

## Team
Everybody on the connected GitHub repository and in the Jira project, as one list with their roles in both. It is read
again while the page is open, and at once when GitHub reports a collaborator change (projects connected before this
feature: press Connect again in Integrations once, so the webhook includes it). Refresh reads it now.

- A person is shown once when their two accounts can be matched: the account that connected the project, or the same full
  name on both sides, marked **Matched by name**. Otherwise they appear once per source.
- A Jira group is shown as one entry, so somebody who is in the project only through a group is not listed in Jira by name.
- Jira's roles need a Jira project administrator. Without that right, the people who can be assigned work are shown.
- If GitHub or Jira cannot be read, the last list stays and the page says why.

**Send ship check to Jira** puts pull request titles, authors, risk, test counts, and team names with roles into the Jira
project, for the Verixa Ship Check app. Everybody who can open that Jira project can read them. Nothing is sent without the press.

## When something looks wrong
| You see | Reason | Do this |
|---|---|---|
| Staging did not answer | The staging site is off or the address is wrong | Start it, or ask your administrator to check `STAGING_BASE_URL` |
| Everything is deployment pending | Staging runs another commit | Deploy the pull request's newest commit |
| The run says "stopped after ... s" | The time limit was reached. Finished results are kept | Ask your administrator to raise `RUN_TIME_LIMIT_MINUTES` |
| Interrupted | The Verixa server restarted during the run | Press Run Now again |
| A new pull request does not appear | GitHub cannot reach Verixa | See "Pull requests do not arrive" in [DEPLOYMENT.md](DEPLOYMENT.md) |
| Needs review on every pull request | No AI provider answers | Ask your administrator to check the model keys |
