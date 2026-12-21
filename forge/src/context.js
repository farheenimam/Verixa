// Reads the facts about a work item, always as the person who is looking (asUser), so nobody sees more than Jira lets them.
import api, { route } from '@forge/api';
import { decide, joinPulls } from './decide';

const PROPERTY = 'verixa.ship-check';  // written by Verixa's backend/ship_check.py
const FIELDS = ['summary', 'status', 'assignee', 'issuelinks', 'project'];
const ISSUE_KEY = /^[A-Z][A-Z0-9_]+-\d+$/;
const PROJECT_KEY = /^[A-Z][A-Z0-9_]+$/;
const MAX_ISSUES = 15;  // shortcut: one page of work in progress, add paging when teams have more

async function jira(path, options) {
  const res = await api.asUser().requestJira(path, { ...options, headers: { Accept: 'application/json', 'Content-Type': 'application/json' } });
  if (!res.ok) throw Object.assign(new Error(`Jira answered ${res.status}`), { status: res.status });
  return res.json();
}

// The operation name is required, and an error or a missing permission comes back as HTTP 200, so both are checked here
async function graph(name, field, selection, id) {
  const query = `query ${name}($id: ID!) { ${field}(id: $id, first: 25) { edges { node { ${selection} } } pageInfo { hasNextPage } } }`;
  const res = await api.asUser().requestTeamworkGraph(query, { id }, name);
  const body = await res.json();
  if (!res.ok || body.errors?.length || !body.data?.[field]) {
    throw new Error(body.errors?.[0]?.message || `Teamwork Graph answered ${res.status}`);
  }
  return { nodes: body.data[field].edges.map(e => e.node).filter(n => n?.id), more: body.data[field].pageInfo?.hasNextPage };
}

const pullsOf = id => graph('verixa_linkedPullRequests', 'jiraWorkItemLinkedExternalPullRequests',
  '... on ExternalPullRequest { id displayId title url status reviewers { approvalStatus } }', id);
const goalsOf = id => graph('verixa_linkedGoals', 'jiraWorkItemGoals', '... on AtlassianGoal { id name url }', id);

/** What Verixa sent to this Jira project: {data} when there is something, {problem} when it could not be read. */
async function verixaOf(projectKey) {
  try {
    const { value } = await jira(route`/rest/api/3/project/${projectKey}/properties/${PROPERTY}`);
    return value?.version === 1 && Array.isArray(value.prs) ? { data: value } : { problem: true };
  } catch (e) {
    return e.status === 404 ? {} : { problem: true };
  }
}

function facts(raw) {
  const f = raw.fields;
  return {
    key: raw.key, id: raw.id, summary: f.summary, status: f.status?.name, assignee: f.assignee?.displayName || null, project: f.project.key,
    blockers: (f.issuelinks || [])
      .filter(l => l.inwardIssue && /blocked by/i.test(l.type?.inward || '') && l.inwardIssue.fields?.status?.statusCategory?.key !== 'done')
      .map(l => ({ key: l.inwardIssue.key, summary: l.inwardIssue.fields?.summary || '' })),
  };
}

async function evaluate(issue, verixa, cloudId, withGoals) {
  const ari = `ari:cloud:jira:${cloudId}:issue/${issue.id}`;
  const [pulls, goals] = await Promise.allSettled([pullsOf(ari), withGoals ? goalsOf(ari) : { nodes: [] }]);
  const problems = [];
  if (pulls.status === 'rejected') {
    console.error('Teamwork Graph, pull requests:', pulls.reason?.message);
    problems.push({ text: 'Pull requests could not be read from the Teamwork Graph.', next: 'Ask an admin to allow this app to read the Teamwork Graph, then try again.' });
  } else if (pulls.value.more) {
    problems.push({ text: 'More than 25 pull requests are linked, and only 25 were checked.', next: 'Check the others by hand.' });
  }
  if (goals.status === 'rejected') console.error('Teamwork Graph, goals:', goals.reason?.message);
  if (verixa.problem) problems.push({ text: "Verixa's results could not be read.", next: 'Try again.' });
  const verixaSentAt = verixa.data?.sent_at || null;
  const joined = joinPulls(issue.key, pulls.status === 'fulfilled' ? pulls.value.nodes : [], verixa.data?.prs || []);
  return {
    issue, pulls: joined, verixaSentAt,
    goals: goals.status === 'fulfilled' ? goals.value.nodes : null,  // null: could not be read
    ...decide({ issue, pulls: joined, verixaSentAt, problems }),
  };
}

export async function checkOne(issueKey, cloudId) {
  const key = String(issueKey || '').trim().toUpperCase();
  if (!ISSUE_KEY.test(key)) throw new Error('Give a Jira work item key, such as SHOP-12.');
  let raw;
  try {
    raw = await jira(route`/rest/api/3/issue/${key}?fields=${FIELDS.join(',')}`);
  } catch (e) {
    throw new Error(e.status === 404 ? `${key} was not found, or you may not open it.` : `${key} could not be read from Jira. Try again.`);
  }
  const issue = facts(raw);
  return evaluate(issue, await verixaOf(issue.project), cloudId, true);
}

export async function checkProject(projectKey, cloudId) {
  if (!PROJECT_KEY.test(projectKey || '')) throw new Error('Open this page from a Jira project.');
  const jql = `project = "${projectKey}" AND statusCategory = "In Progress" ORDER BY priority DESC, updated DESC`;
  const [found, verixa] = await Promise.all([
    jira(route`/rest/api/3/search/jql`, { method: 'POST', body: JSON.stringify({ jql, fields: FIELDS, maxResults: MAX_ISSUES }) }),
    verixaOf(projectKey),
  ]);
  const checks = [];
  for (let i = 0; i < found.issues.length; i += 5) {  // five at a time: the Teamwork Graph limits how fast it is asked
    checks.push(...await Promise.all(found.issues.slice(i, i + 5).map(raw => evaluate(facts(raw), verixa, cloudId, false))));
  }
  const order = { HOLD: 0, REVIEW: 1, SHIP: 2 };
  checks.sort((a, b) => order[a.decision] - order[b.decision]);
  return { checks, more: !!found.nextPageToken, team: verixa.data?.team || [], repo: verixa.data?.repo || null, sentAt: verixa.data?.sent_at || null };
}

export const addComment = (issueKey, body) =>
  jira(route`/rest/api/3/issue/${issueKey}/comment`, { method: 'POST', body: JSON.stringify({ body }) });
