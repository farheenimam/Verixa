import Resolver from '@forge/resolver';
import { addComment, checkOne, checkProject } from './context';
import { decisionComment } from './decide';

const resolver = new Resolver();

// Errors travel as {error}, so the screen can show the sentence instead of a generic failure
const answer = work => async req => {
  try {
    return await work(req);
  } catch (e) {
    console.error(e);
    return { error: e.status ? 'Jira refused or did not answer. Try again.' : e.message };
  }
};

resolver.define('issue', answer(({ context }) => checkOne(context.extension.issue.key, context.cloudId)));
resolver.define('project', answer(({ context }) => checkProject(context.extension.project.key, context.cloudId)));
resolver.define('decide', answer(async ({ payload, context }) => {
  const key = context.extension.issue.key;
  const check = await checkOne(key, context.cloudId);  // checked again now, so the comment never quotes an old screen
  await addComment(key, decisionComment({ choice: payload.choice, note: payload.note, check }));
  return check;
}));

export const handler = resolver.getDefinitions();

/** The Rovo agent's action. Only reads. */
export const checkIssue = answer(async payload => {
  const check = await checkOne(payload.issueKey || payload.context?.jira?.issueKey, payload.context?.cloudId);
  return {
    decision: check.decision, workItem: check.issue,
    reasons: check.reasons.map(({ level, text, next }) => ({ level, text, next })),
    goals: check.goals ? check.goals.map(g => g.name) : 'could not be read',
    pullRequests: check.pulls.map(p => ({ name: p.name, state: p.state, risk: p.verixa?.risk ?? 'unknown', tests: p.verixa?.tests ?? 'unknown' })),
    verixaResultsSentAt: check.verixaSentAt,
  };
});
