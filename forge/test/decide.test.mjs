import assert from 'node:assert/strict';
import { test } from 'node:test';
import { decide, decisionComment, joinPulls } from '../src/decide.js';

const NOW = Date.parse('2026-12-21T12:00:00Z'), FRESH = '2026-12-21T11:00:00Z';
const url = 'https://github.com/o/r/pull/7';
const verixa = (over = {}) => ({ number: 7, title: 'Login', url, state: 'open', issues: ['QA-1'], risk: 'Low', why: [], tests: { passed: 3, failed: 0, not_run: 0, complete: true }, ...over });
const fromGraph = (over = {}) => ({ id: 'g7', title: 'Login', url: `${url}/`, status: 'OPEN', reviewers: [{ approvalStatus: 'APPROVED' }], ...over });
const issue = (over = {}) => ({ key: 'QA-1', assignee: 'Ada', blockers: [], ...over });
const run = ({ g = [fromGraph()], v = [verixa()], i = issue(), sent = FRESH, problems } = {}) =>
  decide({ issue: i, pulls: joinPulls('QA-1', g, v), verixaSentAt: sent, problems, now: NOW });

test('approved, tested, low risk and unblocked ships', () => assert.deepEqual(run(), { decision: 'SHIP', reasons: [] }));

test('the two sources describe one pull request, and closed ones do not count', () => {
  assert.equal(joinPulls('QA-1', [fromGraph()], [verixa()]).length, 1);
  assert.equal(joinPulls('QA-1', [], [verixa({ issues: ['QA-12'] })]).length, 0);
  assert.equal(joinPulls('QA-1', [fromGraph({ status: 'DECLINED' })], []).length, 0);
});

test('a known problem holds', () => {
  assert.equal(run({ i: issue({ blockers: [{ key: 'QA-2', summary: 'Payments' }] }) }).decision, 'HOLD');
  assert.equal(run({ v: [verixa({ tests: { passed: 2, failed: 1, not_run: 0, complete: true } })] }).decision, 'HOLD');
  assert.equal(run({ g: [fromGraph({ reviewers: [{ approvalStatus: 'APPROVED' }, { approvalStatus: 'NEEDSWORK' }] })] }).decision, 'HOLD');
});

test('anything missing or unknown never ships', () => {
  const cases = {
    'no pull request': { g: [], v: [] }, 'nothing from Verixa': { v: [], sent: null }, 'old results': { sent: '2026-12-19T11:00:00Z' },
    'a broken date': { sent: 'nonsense' }, 'never tested': { v: [verixa({ tests: null })] }, 'no score': { v: [verixa({ risk: null })] },
    'zero tests': { v: [verixa({ tests: { passed: 0, failed: 0, not_run: 0, complete: true } })] },
    'half a run': { v: [verixa({ tests: { passed: 1, failed: 0, not_run: 0, complete: false } })] },
    'no approval': { g: [fromGraph({ reviewers: [] })] }, 'graph could not be read': { g: [], problems: [{ text: 'x', next: 'y' }] },
    'nobody assigned': { i: issue({ assignee: null }) }, draft: { g: [fromGraph({ status: 'DRAFT' })] }, 'not in Verixa': { v: [] },
  };
  for (const [name, input] of Object.entries(cases)) assert.equal(run(input).decision, 'REVIEW', name);
});

test('the serious reasons come first', () => {
  assert.equal(run({ i: issue({ assignee: null, blockers: [{ key: 'QA-2', summary: 's' }] }) }).reasons[0].level, 'hold');
});

test('overruling the check needs a note, and the comment records both', () => {
  const check = run({ v: [], sent: null });
  assert.throws(() => decisionComment({ choice: 'ship', note: ' ', check }), /Write why/);
  assert.throws(() => decisionComment({ choice: 'other', check }), /Choose/);
  const text = JSON.stringify(decisionComment({ choice: 'ship', note: 'Hotfix agreed with Ada', check }));
  assert.match(text, /Ship decision: Ship/); assert.match(text, /Hotfix agreed/); assert.match(text, /said REVIEW/);
  assert.equal(decisionComment({ choice: 'hold', check }).type, 'doc');
});
