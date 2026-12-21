# Verixa Ship Check

An Atlassian Forge app for Jira. It answers one question on the work item itself: **is this ready to ship?**

It joins three sources and returns SHIP, REVIEW or HOLD, each with its reasons and next steps:

| Source | What is read |
|---|---|
| Teamwork Graph | linked pull requests, their state and reviews; the goals the work supports |
| Jira | open blockers, assignee, status |
| Verixa | risk and test results of each pull request's latest commit, and the project's team |

- **HOLD**: an open blocker, a failed test, or a reviewer who asked for changes.
- **REVIEW**: something is missing, old or could not be read.
- **SHIP**: none of these.

Modules: `jira:issuePanel`, `jira:projectPage`, `rovo:agent` with one read-only `action`. The app calls no outside service.

## Install

Needs Node 22 and an Atlassian site where you are an administrator.

```bash
npm install -g @forge/cli
cd forge
npm ci
npm test
forge login
forge register "Verixa Ship Check"   # writes your app id into manifest.yml
forge lint
forge deploy
forge install --product jira
```

The Teamwork Graph permissions may need an organization administrator to approve the installation. The Rovo agent needs
Rovo on the site. Everything else works without it.

## Try it

1. In a Jira project, open a work item that is In Progress and open **Verixa Ship Check**. Without Verixa's results it says
   REVIEW and what to do.
2. Link another open work item as "is blocked by". Press **Check again**: it says HOLD and names the blocker.
3. Put the work item key in a pull request's title or branch. With GitHub for Jira installed it comes from the Teamwork Graph.
4. In Verixa, connect the repository and this Jira project, analyse the pull request, press **Run Now**, then
   **Team > Send ship check to Jira**. The panel now shows its risk and tests.
5. Press **Ship it** or **Hold it**. The decision and its reasons are now a comment on the work item.
6. Open **Verixa Ship Check** in the project's sidebar for all work in progress and the team.
7. Ask the **Verixa Ship Check** agent in Rovo: "Is this work item ready to ship?"
