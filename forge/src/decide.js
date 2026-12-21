// The ship decision. Plain rules in code, so the same facts always give the same answer and every answer has reasons.
// HOLD: something is known to be wrong. REVIEW: something is missing or unknown. SHIP: neither.
// What could not be read is never counted as good.

export const STALE_HOURS = 24;

const sameUrl = url => String(url || '').toLowerCase().replace(/\/+$/, '');

/** One list from the Teamwork Graph's pull requests (state, approvals) and Verixa's (risk, tests), joined by address. */
export function joinPulls(issueKey, graphPulls, verixaPulls) {
  const byUrl = new Map();
  for (const p of graphPulls) {
    byUrl.set(sameUrl(p.url) || p.id, {
      name: p.title || p.displayId || 'Pull request', url: p.url, state: String(p.status || 'UNKNOWN').toLowerCase(),
      approvals: (p.reviewers || []).map(r => r?.approvalStatus), verixa: null,
    });
  }
  for (const v of verixaPulls) {
    const known = byUrl.get(sameUrl(v.url));
    if (!known && !(v.issues || []).includes(issueKey)) continue;
    const pull = known || { url: v.url, state: v.state, approvals: null };
    byUrl.set(sameUrl(v.url) || `verixa-${v.number}`, { ...pull, name: `#${v.number} ${v.title}`, verixa: v });
  }
  return [...byUrl.values()].filter(p => !['declined', 'closed'].includes(p.state));
}

/** issue: {key, assignee, blockers}. verixaSentAt: when Verixa last sent its results, or null. problems: what could not be read. */
export function decide({ issue, pulls, verixaSentAt, problems = [], now = Date.now() }) {
  const reasons = [];
  const say = (level, text, next, url) => reasons.push({ level, text, next, url });

  for (const b of issue.blockers) say('hold', `Blocked by ${b.key}: ${b.summary}`, `Finish ${b.key}, or remove the link if it no longer blocks.`);
  for (const p of problems) say('review', p.text, p.next);
  if (!issue.assignee) say('review', 'Nobody is assigned.', 'Assign somebody who answers for this work.');
  if (!pulls.length) say('review', 'No pull request was found for this work item.', `Put ${issue.key} in the pull request's title or branch name.`);

  for (const { name, url, state, approvals, verixa: v } of pulls) {
    const merged = state === 'merged';
    const approved = !!approvals?.includes('APPROVED');
    if (state === 'draft') say('review', `${name} is still a draft.`, 'Mark it ready for review.', url);
    if (!merged && approvals?.includes('NEEDSWORK')) say('hold', `A reviewer asked for changes on ${name}.`, 'Answer the review.', url);
    else if (!merged && !approved) {
      say('review', approvals ? `${name} is not approved.` : `The reviews of ${name} are not known here.`, 'Get it reviewed.', url);
    }
    if (!v) {
      if (verixaSentAt) say('review', `Verixa has no result for ${name}.`, 'Analyse it in Verixa, then send the ship check again.', url);
      continue;
    }
    if (v.tests?.failed) say('hold', `${v.tests.failed} test${v.tests.failed === 1 ? '' : 's'} failed on ${name}.`, 'Fix the failure and run the tests again in Verixa.', url);
    else if (!v.tests?.passed) say('review', `${name} was not tested on its latest commit.`, 'Press Run Now in Verixa.', url);
    else if (!v.tests.complete || v.tests.not_run) say('review', `Not every test ran on ${name}.`, 'Run the tests again in Verixa.', url);
    if (!v.risk) say('review', `${name} has no risk score for its latest commit.`, 'Analyse it in Verixa.', url);
    else if (v.risk === 'High' && !merged && !approved) {
      say('review', `${name} is High risk${v.why?.[0] ? `: ${v.why[0]}` : '.'}`, 'Have somebody who knows this code review it.', url);
    }
  }

  const send = 'In Verixa, open Team and press Send ship check to Jira.';
  if (!verixaSentAt) say('review', 'Verixa has not sent risk or test results to this project.', send);
  else if (!(now - Date.parse(verixaSentAt) < STALE_HOURS * 3600_000)) say('review', `Verixa's results are more than ${STALE_HOURS} hours old.`, send);

  reasons.sort((a, b) => (a.level === 'hold' ? 0 : 1) - (b.level === 'hold' ? 0 : 1));
  return { decision: !reasons.length ? 'SHIP' : reasons[0].level === 'hold' ? 'HOLD' : 'REVIEW', reasons };
}

/** What a person decided, as a Jira comment. Overruling the check needs a note, so the record says why. */
export function decisionComment({ choice, note, check }) {
  const why = String(note || '').trim().slice(0, 1000);
  if (choice !== 'ship' && choice !== 'hold') throw new Error('Choose Ship or Hold.');
  if (choice === 'ship' && check.decision !== 'SHIP' && !why) throw new Error(`The check says ${check.decision}. Write why this ships anyway.`);
  const paragraph = (text, strong) => ({ type: 'paragraph', content: [{ type: 'text', text, ...(strong ? { marks: [{ type: 'strong' }] } : {}) }] });
  const content = [paragraph(`Ship decision: ${choice === 'ship' ? 'Ship' : 'Hold'}`, true)];
  if (why) content.push(paragraph(why));
  content.push(paragraph(`Verixa Ship Check said ${check.decision} at this moment${check.reasons.length ? ':' : '. Nothing stood in the way.'}`));
  if (check.reasons.length) {
    content.push({ type: 'bulletList', content: check.reasons.slice(0, 10).map(r => ({ type: 'listItem', content: [paragraph(r.text)] })) });
  }
  return { type: 'doc', version: 1, content };
}
