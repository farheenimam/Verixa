import { clearCache } from './cache';
// Talks to the FastAPI backend. Same origin, so the session cookie travels with every call.

import type { SavedFile, applyRequest } from './library';

export interface Account {
  name: string;
  email: string | null;
  github_login: string | null;
  two_factor: boolean;
}

export interface TwoFactorStatus {
  enabled: boolean;
  has_password: boolean;          // accounts made with GitHub have none, and must have signed in recently instead
  recovery_codes_left: number;
}

export interface Session {
  account: Account | null;
  github: { login: string; name: string } | null;
  atlassian: { site: string } | null;
  guides_seen: string[];          // pages whose guide this account has already seen
  project: { repo: string; jira_key: string; jira_name: string; webhook_verified: boolean; admin: string | null } | null;  // admin: whose project it is, when it is not this account's own
  permissions: Permission[];
  specs: SavedFile[];
  collection: SavedFile | null;
}

// T-103 what a member may do in the open project; backend/access.py checks every one of them again
export type Permission = 'view_analysis' | 'run_analysis' | 'view_tests' | 'run_tests' | 'manage_tests' | 'view_bugs' | 'create_bugs'
  | 'edit_bugs' | 'manage_bugs' | 'view_jira' | 'manage_jira';
export type Role = 'developer' | 'tester' | 'project_manager' | 'viewer';
export interface Member {
  id: number; name: string; who: string | null; role: Role; permissions: Permission[]; joined: boolean; is_you: boolean; added_at: string | null;
}
export interface Access {
  can_manage: boolean; admin: string; permissions: Record<Permission, string>; needs: Partial<Record<Permission, Permission>>;
  roles: Record<Role, Permission[]>; members: Member[];
}
export interface Workspace { member_id: number | null; repo: string | null; admin: string | null; role: Role | 'admin'; joined: boolean; open: boolean }

// T-104 the Jira board
export interface JiraTask {
  id: number; key: string; url: string; summary: string; kind: string; is_epic: boolean; module: string | null; status_id: string;
  assignee: string | null; sprint: string | null; link: string | null; words: string[]; bug_of: string | null;
  verdict: 'passed' | 'failed' | 'partial' | 'none' | null; note: string | null; checked_at: string | null; moved_at: string | null;
}
export interface JiraSettings { methodology: 'kanban' | 'scrum'; auto_file: boolean; auto_done: boolean; initial_status?: string; done_status?: string }
export type JiraBoard = { jira_key: string; jira_name: string; tasks: JiraTask[] } & ({ configured: false } | (Required<JiraSettings> & {
  configured: true; statuses: { id: string; name: string; category: 'new' | 'indeterminate' | 'done' }[]; synced_at: string | null; error: string | null; mcp: boolean }));

export interface Targets {
  repos: string[];
  projects: { key: string; name: string }[];
}

export interface ConnectResult {
  jira: string;            // "Project name (KEY)"
  delivered: boolean;      // GitHub's test delivery arrived
  steps: string[];
  warning: string | null;
}

// T-101 /api/team: everybody on the GitHub repository and the Jira project, one entry per person
export interface TeamMember {
  name: string; is_group: boolean; is_you: boolean; open_prs: number;
  matched_by: 'account' | 'name' | null;   // how the GitHub and the Jira person were joined
  github: { login: string; role: string } | null;
  jira: { role: string } | null;
}
export interface Team {
  repo: string; jira_key: string; jira_name: string; members: TeamMember[];
  sources: Record<'github' | 'jira', { synced_at: string | null; error: string | null }>;
}

// ---- Risk Analysis (Deliverable 2) ----
// One assessment, exactly as backend/agent_db.py writes it. Every field comes from the Analysis
// Agent: the label and score from its rules, the reasoning and test areas from its model call.
export type RiskLabel = 'Low' | 'Medium' | 'High';
// T-084 /api/analysis/overview
export interface OverviewGroup { name: string; High: number; Medium: number; Low: number; total: number; prs: number[] }
export interface Overview {
  days: number;
  trend: { day: string; High: number; Medium: number; Low: number }[];
  developers: OverviewGroup[]; modules: OverviewGroup[]; files: OverviewGroup[];
  scores: { score: number; count: number }[];
  status: Partial<Record<'total' | 'queued' | 'running' | 'scored' | 'needs_human_review' | 'failed', number>>
    & { success_rate?: number | null; median_seconds?: number | null };
  leaderboard: { id: number; pr_number: number; title: string | null; author: string | null; score: number | null; module: string | null }[];
}
export type RiskState = 'queued' | 'running' | 'scored' | 'needs_human_review' | 'failed';

export interface Assessment {
  id: number;
  repo: string;
  pr_number: number;
  head_sha: string;
  title: string | null;
  pr_url: string | null;
  author: string | null;
  state: RiskState;
  risk_label: RiskLabel | null;
  base_label: RiskLabel | null;     // before the minimum-label floors were applied
  score: number | null;
  module: string | null;
  modules_touched: string[];
  files_changed: number | null;
  lines_changed: number | null;
  past_defects: number | null;
  defect_history: 'found' | 'none' | 'unknown' | 'pending';  // T-099: apart from the run's status
  sensitivity: string | null;
  scoring_basis: string | null;
  risk_factors: string[];           // the rule trace, one line per factor
  reasoning: string | null;
  test_areas: string[];
  model_used: string | null;
  concern: string | null;           // the model's doubt about the rule label. The label itself never changes
  attempts: number;                 // how many tries the Manager needed (retry cap is 3)
  errors: string[];
  created_at: string | null;
  updated_at: string | null;
}

export interface RiskFeed {
  project: { repo: string; jira_key: string; webhook_verified: boolean } | null;
  items: Assessment[];
  counts: Partial<Record<RiskLabel | 'total' | 'pending' | 'scored' | 'needs_review' | 'failed', number>>;
  agent_available: boolean;
}

// T-038: a pull request's changed files, read from GitHub on request, with a risk each and the imports between them
export interface PrFile {
  path: string;
  status: string | null;
  additions: number;
  deletions: number;
  risk: RiskLabel;
  why: string;
  folder: string;
}
export interface PrFiles {
  head_sha: string;
  same_commit: boolean;       // false: the PR has newer commits than the analysed one
  total_files: number;
  shown_files: number;
  scanned_for_imports: number;
  files: PrFile[];
  edges: [string, string][];  // [importer, imported]
}
export interface PastRun { run_id: string | null; started: string | null; messages: LiveEvent[] }
// T-096: one pull request of the connected repository, analysed or not, as saved from GitHub
export interface RepoPull {
  number: number;
  title: string | null;
  author: string | null;
  state: 'open' | 'closed' | 'merged';
  draft: boolean;
  url: string | null;
  head_sha: string | null;
  head_ref: string | null;  // T-099: source branch, null until GitHub's list is read again
  base_ref: string | null;  // T-099: target branch
  created_at: string | null;
  updated_at: string | null;
  analysis_id: number | null;
}
export interface RepoPulls {
  listed_at: string | null; stale: boolean; items: RepoPull[];
  branch: string | null; branches: { name: string; pulls: number }[];  // T-099: every branch, whatever is selected
}

export class ApiError extends Error {
  constructor(message: string, public status: number, public detail: any) {
    super(message);
  }
}

export interface TestRunSummary {
  approval_id: number;
  pr_number: number;
  head_sha: string | null;
  risk_label: RiskLabel | null;  // the pull request's risk at the tested commit
  state: 'running' | 'results_ready' | 'failed' | 'interrupted';
  note: string | null;
  created_at: string | null;
  finished_at: string | null;
  counts: { passed: number; failed: number; skipped: number; deployment_pending: number; real_bug: number };
  runs: { run_id: string; kind: string; status: string; reason: string | null; deployment: string | null; results: TestResultItem[] }[];
  steps: { at: string; text: string; level: 'info' | 'ok' | 'warn' | 'error' }[];
}

// T-047 coverage gaps and T-048/T-049 drafted tests (gate 2)
export interface Gap { area: string; source: 'module' | 'test_area'; kind: 'ui' | 'api'; priority: 'high' | 'medium' | 'low'; words: string[]; reason: string }
export interface GapReport {
  state: 'checked' | 'no_analysis'; reason: string; gaps: Gap[]; vague: string[]; more: number;
  covered: { area: string; source: string; by: string[]; words: string[] }[];
}
export interface TestDraftItem {
  id: number; pr_number: number; head_sha: string | null; area: string; kind: 'ui' | 'api'; priority: Gap['priority'];
  name: string; content: string; source: 'model' | 'template'; model: string | null; compiled: boolean; errors: string[];
  reason: string | null; state: 'pending' | 'approved' | 'rejected'; approval_id: number | null; decided_by: number | null;
  decided_at: string | null; note: string | null; created_at: string | null;
}

// T-072 ticket drafts and T-074 gate 3
export interface TicketDraftBody {
  title: string; summary: string; severity: 'high' | 'medium' | 'low'; basis: 'agent_approved' | 'needs_human_review' | 'evidence_only';
  test: string; environment: Record<string, string>; steps: string[]; expected: string | null; actual: string | null;
  hypothesis: string | null; confidence: string | null; claims: { text: string; cites: string[] }[];
  evidence: { ref: string; text: string }[]; attachments: { ref: string; kind: string; path: string; attach: boolean; why: string }[];
  labels: string[]; review_notes: string[];
}
export interface TicketItem {
  id: number; pr_number: number | null; head_sha: string | null; run_id: string | null; test_id: string; title: string;
  severity: TicketDraftBody['severity']; basis: TicketDraftBody['basis']; model: string | null;
  state: 'draft' | 'rejected' | 'approved' | 'filed'; draft: TicketDraftBody; approval_id: number | null;
  decided_by: number | null; decided_at: string | null; note: string | null; jira_key: string | null; jira_url: string | null;
  filed_by: string | null; filed_at: string | null; created_at: string | null;
}

// T-086 one pull request's way through the agents and the three gates
export type StageState = 'done' | 'running' | 'waiting' | 'warn' | 'failed' | 'skipped' | 'pending';
export interface WorkflowStage {
  key: 'received' | 'analysis' | 'manager' | 'scored' | 'gate1' | 'test' | 'gate2' | 'report' | 'gate3' | 'jira';
  agent: 'github' | 'analysis' | 'manager' | 'test' | 'report' | 'person' | 'jira'; label: string; state: StageState; detail: string;
  retries?: number; keys?: string[]; label_value?: string | null; model?: string | null; bugs?: number; at?: string | null;
}
export interface Workflow {
  pr_number: number; found: boolean; head_sha?: string; title?: string | null;
  outcome: 'none' | 'running' | 'waiting_for_you' | 'done' | 'failed'; stages: WorkflowStage[];
  steps: { at: string | null; event: string; stage: string; level: string; text: string }[];
}

// T-062: one test (Playwright) or request (Newman) of a run, with its evidence files
export interface TestResultItem {
  test_id: string; title: string; file: string; line: number; status: 'passed' | 'failed' | 'skipped' | string;
  classification: 'real_bug' | 'timeout' | 'deployment_pending' | null; note: string | null; error: string | null;
  attempts: number; duration_ms: number; evidence: { kind: 'screenshot' | 'trace' | 'console' | 'network'; path: string }[];
}

export const evidenceUrl = (runId: string, path: string) =>
  `/api/runs/${encodeURIComponent(runId)}/evidence?path=${encodeURIComponent(path)}`;
// T-063: Playwright's Trace Viewer served by Verixa; it fetches the trace from the evidence route, same origin and session
export const traceViewerUrl = (runId: string, path: string) =>
  `/trace-viewer/index.html?trace=${encodeURIComponent(new URL(evidenceUrl(runId, path), location.href).href)}`;

// Called on a 401, which only ever means the session is gone. App.tsx decides what to do.
let onSessionLost = () => {};
export function whenSessionLost(handler: () => void) {
  onSessionLost = handler;
}

async function request<T>(path: string, body?: object): Promise<T> {
  const res = await fetch(path, {
    method: body ? 'POST' : 'GET',
    credentials: 'same-origin',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return null as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401) { clearCache(); onSessionLost(); }
    throw new ApiError(typeof data.detail === 'string' ? data.detail : 'Something went wrong', res.status, data.detail);
  }
  return data;
}

export const api = {
  session: () => request<Session>('/api/session'),
  targets: () => request<Targets>('/api/targets'),
  connect: (repo: string, projectKey: string) => request<ConnectResult>('/api/connect', { repo, project_key: projectKey }),
  // Saves, updates and deletes together. The server applies all of it or none of it.
  applyLibrary: (body: ReturnType<typeof applyRequest>) => request<unknown>('/api/library/apply', body),

  team: () => request<Team>('/api/team'),
  refreshTeam: () => request<Team>('/api/team/refresh', {}),
  members: () => request<Access>('/api/members'),
  addMember: (who: string, role: Role) => request<Member>('/api/members', { who, role }),
  changeMember: (id: number, role: Role, permissions?: Permission[]) => request<Member>(`/api/members/${id}`, { role, permissions }),
  removeMember: (id: number) => request<null>(`/api/members/${id}/remove`, {}),
  workspaces: () => request<{ items: Workspace[] }>('/api/members/workspaces'),
  joinWorkspace: (id: number) => request<null>(`/api/members/${id}/join`, {}),
  leaveWorkspace: (id: number) => request<null>(`/api/members/${id}/leave`, {}),
  openWorkspace: (member_id: number | null) => request<null>('/api/members/open', { member_id }),
  jiraBoard: () => request<JiraBoard>('/api/jira'),
  syncJira: () => request<JiraBoard>('/api/jira/sync', {}),
  setUpJira: (settings: JiraSettings) => request<JiraBoard>('/api/jira/settings', settings),
  linkTask: (id: number, words: string) => request<JiraBoard>(`/api/jira/tasks/${id}/link`, { words }),
  disconnectMcp: () => request<void>('/api/jira/mcp/disconnect', {}),
  sendShipCheck: () => request<{ prs: number; members: number }>('/api/team/ship-check', {}),

  // Risk Analysis. The feed is polled while anything is still being scored.
  riskFeed: () => request<RiskFeed>('/api/analysis/pull-requests?limit=200'),  // the charts read up to 200 rows
  overview: (days: number) => request<Overview>(`/api/analysis/overview?days=${days}`),
  // Scores a pull request now instead of waiting for GitHub. Runs the agent and answers when done,
  // so it can take as long as the model chain takes.
  analysePr: (prNumber: number) => request<Assessment>('/api/analysis/analyse', { pr_number: prNumber }),
  prFiles: (id: number) => request<PrFiles>(`/api/analysis/pull-requests/${id}/files`),
  prLog: (id: number) => request<{ runs: PastRun[] }>(`/api/analysis/pull-requests/${id}/log`),
  // T-099: with a branch, only the pull requests coming from or going into it
  repoPulls: (branch = '') => request<RepoPulls>(`/api/analysis/repo-pulls${branch ? `?branch=${encodeURIComponent(branch)}` : ''}`),
  // Reads GitHub's list again when the saved one is stale, or always with force
  syncPulls: (force = false, branch = '') => request<RepoPulls>(`/api/analysis/repo-pulls/sync?${new URLSearchParams({
    ...(force ? { force: 'true' } : {}), ...(branch ? { branch } : {}) })}`, {}),

  // T-046 Run Now (gate 1): starts the Test Library on staging for one pull request; results are read with testRuns
  runNow: (prNumber: number) => request<{ approval_id: number; state: string }>('/api/runs', { pr_number: prNumber }),
  testRuns: (prNumber: number) => request<{ items: TestRunSummary[] }>(`/api/runs?pr_number=${prNumber}`),
  // before Run Now: is staging running this pull request's commit? If not, every test would be deployment pending
  stagingStatus: (prNumber: number) => request<{ configured: boolean; deployment: 'deployed' | 'pending' | 'unknown';
    staging_commit: string | null; head_sha: string | null }>(`/api/runs/staging?pr_number=${prNumber}`),
  allRuns: () => request<{ items: TestRunSummary[] }>('/api/runs?limit=50'),
  gaps: (prNumber: number) => request<GapReport & { pr_number: number; head_sha: string | null }>(`/api/runs/gaps?pr_number=${prNumber}`),
  drafts: (prNumber: number) => request<{ items: TestDraftItem[] }>(`/api/drafts?pr_number=${prNumber}`),
  draftTests: (prNumber: number) => request<{ gaps: GapReport; items: TestDraftItem[] }>('/api/drafts', { pr_number: prNumber }),
  approveDraft: (id: number, content?: string) =>
    request<{ draft: TestDraftItem }>(`/api/drafts/${id}/approve`, content === undefined ? {} : { content }),
  rejectDraft: (id: number, note: string) => request<{ draft: TestDraftItem }>(`/api/drafts/${id}/reject`, { note }),
  tickets: () => request<{ items: TicketItem[] }>('/api/tickets'),
  workflow: (prNumber: number) => request<Workflow>(`/api/workflow?pr_number=${prNumber}`),
  approveTicket: (id: number, edits: { title?: string; summary?: string }) => request<TicketItem>(`/api/tickets/${id}/approve`, edits),
  editTicket: (id: number, edits: { title?: string; summary?: string }) => request<TicketItem>(`/api/tickets/${id}/edit`, edits),
  fileTicket: (id: number) => request<TicketItem>(`/api/tickets/${id}/file`, {}),
  rejectTicket: (id: number, note: string) => request<TicketItem>(`/api/tickets/${id}/reject`, { note }),
  evidenceText: async (runId: string, path: string) => {
    const res = await fetch(evidenceUrl(runId, path), { credentials: 'same-origin' });
    if (!res.ok) throw new ApiError(res.status === 404 ? 'This evidence file is gone' : 'Could not read the evidence', res.status, null);
    return res.text();
  },

  // Two-step verification. Changing it asks for the password again, and turning it off also asks for a code.
  twoFactor: () => request<TwoFactorStatus>('/auth/2fa'),
  setupTwoFactor: (password: string) => request<{ qr: string; secret: string }>('/auth/2fa/setup', { password }),
  enableTwoFactor: (code: string) => request<{ account: Account; recovery_codes: string[] }>('/auth/2fa/enable', { code }),
  disableTwoFactor: (password: string, code: string) => request<{ account: Account }>('/auth/2fa/disable', { password, code }),
  newRecoveryCodes: (password: string, code: string) => request<{ recovery_codes: string[] }>('/auth/2fa/recovery-codes', { password, code }),

  // Profile. Deleting asks for the password again, and a code when two-step verification is on.
  guideSeen: (page: string) => request<null>('/api/account/guides', { page }),  // T-077
  renameAccount: (name: string) => request<{ account: Account }>('/api/account/name', { name }),
  deleteAccount: (password: string, code: string) => request<null>('/api/account/delete', { password, code }),
};

export type Stage = 'received' | 'changes' | 'history' | 'ci' | 'rules' | 'model' | 'manager' | 'saved';

// One step of an agent run, pushed by the server over the WebSocket at /api/live
export interface LiveEvent {
  type: 'agent';
  repo: string;
  pr: number;
  run_id: string | null;
  at: string;
  event: string;
  text: string;
  level: 'info' | 'ok' | 'warn' | 'error';
  done: boolean;     // the last message of a run: the result is saved, or it stopped
  stage: Stage;      // T-038: which analysis stage this step belongs to
  replay?: boolean;  // sent again because the page connected while the run was going on
}

// Opens the live status connection and keeps it open: it reconnects with a growing delay after a drop,
// and pings every 25 seconds so tunnels such as ngrok do not close it while the screen is idle.
export function openLive(onEvent: (event: LiveEvent) => void, onStatus: (connected: boolean) => void): () => void {
  let socket: WebSocket | null = null;
  let stopped = false, delay = 1000, retry = 0, ping = 0;

  const connect = () => {
    socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/live`);
    socket.onopen = () => {
      delay = 1000;
      onStatus(true);
      ping = window.setInterval(() => { if (socket?.readyState === WebSocket.OPEN) socket.send('ping'); }, 25000);
    };
    socket.onmessage = message => {
      try {
        const data = JSON.parse(message.data);
        if (data?.type === 'agent') onEvent(data as LiveEvent);
      } catch { /* not a message for this page */ }
    };
    socket.onclose = event => {
      clearInterval(ping);
      onStatus(false);
      if (stopped) return;
      if (event.code === 4401) return onSessionLost();  // signed out in another tab
      retry = window.setTimeout(connect, delay);
      delay = Math.min(delay * 2, 30000);
    };
  };

  connect();
  return () => {
    stopped = true;
    clearTimeout(retry);
    clearInterval(ping);
    socket?.close();
  };
}

// Forgets saved GitHub and Atlassian sign ins that stopped working, then asks for them again.
export async function linkAgain(): Promise<void> {
  await fetch('/auth/relink', { method: 'POST', credentials: 'same-origin' });
  location.href = '/auth/start';
}

export async function signOut(): Promise<boolean> {
  try {
    clearCache();
    const res = await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' });
    return res.ok || res.status === 401;  // 401: already signed out
  } catch {
    return false;
  }
}

