import type { View } from './Rail';

// T-077: what the guide says on each page. `at` is the part of the screen a step is about; without one, or while that
// part is not on the screen yet, the guide speaks from its corner.
export interface GuideStep { title: string; text: string; at?: string }

const rail = (label: string) => `.rail [aria-label="${label}"]`;
const tab = (key: string) => `.rnav [data-tab="${key}"]`;

// The order a pull request, and so a new user, goes through the app
export const FLOW: View[] = ['connect', 'library', 'risk', 'tests', 'agents', 'jira', 'team'];
export const PAGE_NAME: Record<View, string> = {
  connect: 'Integrations', library: 'Test Library', risk: 'Risk Analysis', tests: 'Test Runs', agents: 'Agent Workflow', jira: 'Jira Board', team: 'Team',
  security: 'Security', profile: 'Profile',
};

export const GUIDE: Record<View, GuideStep[]> = {
  connect: [
    { title: 'Welcome to Verixa', text: 'I will show you where to go, what to click and what happens next. You can leave at any time and click me to see this again.' },
    { at: '.connect .sec:nth-of-type(2)', title: 'Link GitHub and Jira', text: 'One button here asks you to approve both. When that is done, this step turns green.' },
    { at: '.connect .sec:nth-of-type(3)', title: 'Choose what Verixa watches', text: 'Pick your repository and Jira project, then press Connect and create webhook.' },
    { at: '.connect .sec:nth-of-type(4)', title: 'The webhook is made for you', text: 'It tells Verixa about each new pull request. There is nothing to set up by hand.' },
    { at: rail('Test Library'), title: 'Next, add your tests', text: 'Your Playwright and Postman tests live in the Test Library.' },
    { at: rail('Risk Analysis'), title: 'Then see the risk', text: 'Every pull request gets a risk score here, with the reasons.' },
    { at: rail('Test Runs'), title: 'Run the tests', text: 'Start a run, read the results, and approve drafted tests and bug tickets. Nothing runs until you press Run Now.' },
    { at: rail('Agent Workflow'), title: 'Follow the agents', text: 'This page shows how far each pull request has got, and where it is waiting for you.' },
    { at: rail('Jira Board'), title: 'Keep Jira up to date', text: 'Your Jira tasks and what the tests say about each one. Say whether your team uses Kanban or Scrum here.' },
    { at: rail('Team'), title: 'Work as a team', text: 'See who is on the project, add people, and decide what each of them may do.' },
  ],
  library: [
    { at: '.tabs .tab:nth-child(1)', title: 'Two kinds of tests', text: 'Playwright specs test your screens. The next tab holds the Postman collection that tests your API.' },
    { at: '.pane:not([hidden]) .drop', title: 'Add your files', text: 'Drop your files here or click to browse. Each one is checked at once, and any problem is explained.' },
    { at: '.workspace:not(.connect) .side', title: 'Review the changes', text: 'Everything you add, replace or delete is listed here before it is saved.' },
    { at: '.workspace:not(.connect) .bar-actions .btn:last-child', title: 'Confirm the import', text: 'Press Confirm import to save. Until then, nothing in your library changes.' },
  ],
  risk: [
    { at: tab('prs'), title: 'Your pull requests', text: 'New pull requests appear here by themselves and are scored Low, Medium or High.' },
    { at: '.rpanel:not([hidden]) tr.risk-row', title: 'Open a pull request', text: 'Click a row to see why it got its score and what to test. Re-Analyze scores it again, and Run Now starts its tests.' },
    { at: tab('overview'), title: 'The whole picture', text: 'Overview shows how risk changes over time and which parts of the code need care.' },
    { at: tab('live'), title: 'Watch the agents work', text: 'While a pull request is being analysed, each step shows up here live.' },
  ],
  tests: [
    { at: '[aria-label="Run the tests for a pull request"]', title: 'Start a test run', text: 'Type a pull request number and press Run Now. The tests run on staging, and only when you press it.' },
    { at: tab('results'), title: 'Read the results', text: 'See what passed and what failed, with screenshots, logs and traces for each failure.' },
    { at: tab('drafts'), title: 'Approve drafted tests', text: 'When a change has no test, Verixa drafts one. It joins your library only if you approve it.' },
    { at: tab('tickets'), title: 'Approve bug tickets', text: 'Each real bug gets a ticket draft with its evidence. Edit it, then approve it to file it in Jira, or reject it. The Jira Board can file them for you if you allow it there.' },
  ],
  agents: [
    { at: '[aria-label="Pick a pull request"]', title: 'Pick a pull request', text: 'Choose the one you want to follow.' },
    { at: '.wf-track', title: 'See where it is', text: 'Each card is one stage. A stage that waits for you is marked, so you always know what to do next.' },
  ],
  jira: [
    { at: '.jira-setup, .jira-tools', title: 'Kanban or Scrum', text: 'Say how your team works. Verixa then reads the statuses and every task of your Jira project.' },
    { at: '.jira-auto', title: 'You decide what runs by itself', text: 'Verixa can file bugs and move tasks to Done when their tests pass. A task whose tests fail is never moved.' },
    { at: '.jira-card', title: 'Open a task', text: 'See what the last run said about it. If the wrong tests are matched, type the words that describe it.' },
  ],
  team: [
    { at: '.access', title: 'Who may do what', text: 'The admin adds people by email or GitHub username, gives a role, and can switch each permission on or off.' },
    { at: '.team-view .rtable:not(.access)', title: 'Everybody on this project', text: 'People from the GitHub repository and the Jira project, in one list. Changes there show up here.' },
    { at: '.team-view .btn', title: 'Share it with Jira', text: 'Send the risk, test results and team to your Jira project, where the Verixa Ship Check app reads them.' },
  ],
  security: [
    { at: '.workspace.security .sec', title: 'Protect your account', text: 'Turn on two-step verification with any authenticator app, and keep the recovery codes somewhere safe.' },
  ],
  profile: [
    { title: 'Your profile', text: 'Change your name here. You can also delete your account and everything in it.' },
  ],
};

export const LOCKED: GuideStep[] = [
  { at: '.lock .btn', title: 'Connect a repository first', text: 'This page opens once GitHub and Jira are linked. Press this button to set that up.' },
];
