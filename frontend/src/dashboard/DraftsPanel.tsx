/* Drafted tests (T-048) and gate 2 (T-049): the coverage gaps of a pull request, the test the Test Agent drafted for
 * each, and the tester's decision. A drafted test joins the Test Library only when it is approved here; an edited draft
 * is compiled again by the server before it is accepted. Nothing is invented: every value comes from /api/runs/gaps and
 * /api/drafts.
 */
import { useCallback, useEffect, useState } from 'react';
import { useCan } from './access';
import { ApiError, api, type GapReport, type TestDraftItem } from './api';
import { ago } from './riskParts';
import { useToast } from './Toast';

const PRIORITY = { high: 'high', medium: 'med', low: 'low' } as const;
const STATE_CLS = { pending: 'needs_human_review', approved: 'scored', rejected: 'failed' } as const;
const STATE = { pending: 'Waiting for you', approved: 'Approved, in the library', rejected: 'Rejected' } as const;

function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    const errs = e.detail && typeof e.detail === 'object' && Array.isArray(e.detail.errors) ? e.detail.errors : null;
    return errs ? `It does not compile: ${errs.slice(0, 3).join('; ')}` : e.message;
  }
  return fallback;
}

function Draft({ d, onDecided }: { d: TestDraftItem; onDecided: (d: TestDraftItem) => void }) {
  const toast = useToast();
  const can = useCan();
  const [text, setText] = useState(d.content);
  const [why, setWhy] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const edited = text !== d.content;
  const pending = d.state === 'pending';

  async function approve() {
    setBusy(true);
    try {
      const r = await api.approveDraft(d.id, edited ? text : undefined);
      onDecided(r.draft);
      toast(`${d.kind === 'ui' ? d.name : 'The request'} was added to the Test Library`);
    } catch (e) { toast(errorText(e, 'Could not approve the draft').slice(0, 300)); }
    finally { setBusy(false); }
  }
  async function reject() {
    if (!why.trim()) { toast('Say why, so the next draft can be better'); return; }
    setBusy(true);
    try { onDecided((await api.rejectDraft(d.id, why.trim())).draft); }
    catch (e) { toast(errorText(e, 'Could not reject the draft').slice(0, 200)); }
    finally { setBusy(false); }
  }

  return (
    <tr><td className="rdetail" colSpan={5}><div className="rdetail-in">
      {d.reason && <p className="muted">Why it is a gap: {d.reason}.</p>}
      <p className="muted">
        {d.source === 'model' ? `Drafted by ${d.model ?? 'the model'}` : 'Drafted from Verixa’s template (no model answered): a starting point to extend'}
        {' · '}{d.compiled ? (d.kind === 'ui' ? 'compiles with TypeScript strict' : 'valid collection, script parses') : 'did not compile'}
      </p>
      {d.errors.length > 0 && <pre className="ev-log ev-error">{d.errors.join('\n')}</pre>}
      <label className="draft-code">
        <span className="muted">{d.kind === 'ui' ? d.name : 'Postman request (Collection v2.1)'}{pending ? ' · you can edit it before approving' : ''}</span>
        <textarea value={text} onChange={e => setText(e.target.value)} readOnly={!pending || busy} spellCheck={false}
                  rows={Math.min(24, Math.max(8, text.split('\n').length))} aria-label={`Drafted test for ${d.area}`} />
      </label>
      {pending ? (
        <div className="rmeta draft-acts">
          <button className="btn sm" onClick={approve} disabled={busy || !can('manage_tests')}>{busy ? 'Saving…' : edited ? 'Approve my edit' : 'Approve and add to library'}</button>
          {edited && <button className="btn ghost sm" onClick={() => setText(d.content)} disabled={busy}>Undo my edit</button>}
          {rejecting ? (
            <span className="draft-reject">
              <input value={why} onChange={e => setWhy(e.target.value.slice(0, 1000))} placeholder="Why reject it?"
                     aria-label="Reason for rejecting" onKeyDown={e => { if (e.key === 'Enter' && !busy) reject(); }} autoFocus />
              <button className="btn ghost sm danger" onClick={reject} disabled={busy}>Reject</button>
              <button className="btn ghost sm" onClick={() => setRejecting(false)} disabled={busy}>Cancel</button>
            </span>
          ) : <button className="btn ghost sm danger" onClick={() => setRejecting(true)} disabled={busy || !can('manage_tests')}>Reject…</button>}
        </div>
      ) : (
        <p className="muted">{STATE[d.state]}{d.decided_at ? ` ${ago(d.decided_at)}` : ''}{d.note ? `: ${d.note}` : ''}</p>
      )}
    </div></td></tr>
  );
}

export default function DraftsPanel({ prs, hidden }: { prs: number[]; hidden: boolean }) {
  const toast = useToast();
  const can = useCan();
  const [pr, setPr] = useState<number | null>(prs[0] ?? null);
  const [typed, setTyped] = useState('');
  const [gaps, setGaps] = useState<GapReport | null>(null);
  const [drafts, setDrafts] = useState<TestDraftItem[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (pr === null && prs.length) setPr(prs[0]); }, [prs, pr]);
  const load = useCallback(async (n: number) => {
    setGaps(null); setDrafts(null);
    try {
      const [g, d] = await Promise.all([api.gaps(n), api.drafts(n)]);
      setGaps(g); setDrafts(d.items);
    } catch (e) { toast(errorText(e, 'Could not read the drafts').slice(0, 200)); setDrafts([]); }
  }, [toast]);
  useEffect(() => { if (!hidden && pr !== null) load(pr); }, [hidden, pr, load]);

  async function draftNow() {
    if (pr === null) return;
    setBusy(true);
    try {
      const r = await api.draftTests(pr);
      setGaps(r.gaps);
      setDrafts(cur => [...r.items, ...(cur ?? []).filter(d => d.state !== 'pending')]);
      toast(r.items.length ? `Drafted ${r.items.length} test${r.items.length === 1 ? '' : 's'} for review` : 'No gaps: nothing to draft');
    } catch (e) { toast(errorText(e, 'Could not draft tests').slice(0, 200)); }
    finally { setBusy(false); }
  }
  function choose() {
    const n = Number(typed.trim());
    if (Number.isInteger(n) && n > 0) { setPr(n); setTyped(''); } else toast('Enter the pull request number, for example 4');
  }
  const decided = (d: TestDraftItem) => setDrafts(cur => (cur ?? []).map(x => x.id === d.id ? d : x));
  const waiting = (drafts ?? []).filter(d => d.state === 'pending').length;

  return (
    <>
      <div className="prs-head">
        <h2 className="rcard-title">Drafted tests <span className="muted">· gate 2: nothing joins the library without you</span></h2>
        <div className="prs-tools">
          {prs.length > 0 && (
            <select className="rg-select" aria-label="Pull request" value={pr ?? ''} onChange={e => setPr(Number(e.target.value))}>
              {[...new Set([...(pr !== null ? [pr] : []), ...prs])].map(n => <option key={n} value={n}>PR #{n}</option>)}
            </select>
          )}
          <span className="risk-ask draft-pick">
            <input value={typed} onChange={e => setTyped(e.target.value.replace(/\D/g, '').slice(0, 7))} placeholder="PR #"
                   aria-label="Pull request number" inputMode="numeric" onKeyDown={e => { if (e.key === 'Enter') choose(); }} />
          </span>
          <button className="btn sm" onClick={draftNow} disabled={busy || pr === null || !can('manage_tests')}>{busy ? 'Drafting…' : 'Draft tests for gaps'}</button>
        </div>
      </div>

      {pr === null ? <div className="empty"><b>Pick a pull request</b>Its coverage gaps and drafted tests appear here.</div>
      : !gaps || !drafts ? <div className="empty"><b>Loading</b>Reading the gaps and drafts of PR #{pr}.</div>
      : <>
        <p className="muted draft-gaps" aria-live="polite">
          {gaps.state !== 'checked' ? `Gaps not checked: ${gaps.reason}.`
            : gaps.gaps.length ? `${gaps.gaps.length + gaps.more} area${gaps.gaps.length + gaps.more === 1 ? '' : 's'} of PR #${pr} ha${gaps.gaps.length + gaps.more === 1 ? 's' : 've'} no test: ${gaps.gaps.map(g => g.area).join(', ')}${gaps.more ? ` and ${gaps.more} more` : ''}.`
            : `Every area of PR #${pr} has a test (${gaps.covered.length} covered).`}
          {gaps.vague.length > 0 && ` Too vague to test: ${gaps.vague.join(', ')}.`}
          {waiting > 0 && ` ${waiting} draft${waiting === 1 ? '' : 's'} wait${waiting === 1 ? 's' : ''} for your decision.`}
        </p>
        {!drafts.length ? <div className="empty"><b>No drafted tests</b>{gaps.gaps.length ? 'Press Draft tests for gaps, or Run Now, which drafts them after its results.' : 'Nothing to draft for this pull request.'}</div>
        : (
          <div className="tablewrap">
            <table className="grid risk-grid">
              <thead><tr><th>Area with no test</th><th>Kind</th><th>Priority</th><th>Draft</th><th className="ract">Decision</th></tr></thead>
              {drafts.map(d => {
                const isOpen = open === d.id;
                return (
                  <tbody key={d.id}>
                    <tr className={'risk-row' + (isOpen ? ' open' : '')} tabIndex={0} aria-expanded={isOpen}
                        onClick={() => setOpen(isOpen ? null : d.id)}
                        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(isOpen ? null : d.id); } }}>
                      <td><div className="rpr-title">{d.area}</div><div className="rpr-meta">{d.kind === 'ui' ? d.name : 'request in “Verixa drafts”'}</div></td>
                      <td><span className="tr-kind">{d.kind === 'ui' ? 'UI' : 'API'}</span></td>
                      <td><span className={'rbadge ' + PRIORITY[d.priority]}><i></i>{d.priority}</span></td>
                      <td className="muted">{d.compiled ? 'Compiles' : 'Does not compile'} · {d.source === 'model' ? 'model' : 'template'}</td>
                      <td className="ract"><span className={'rstate ' + STATE_CLS[d.state]}>{STATE[d.state]}</span></td>
                    </tr>
                    {isOpen && <Draft d={d} onDecided={decided} />}
                  </tbody>
                );
              })}
            </table>
          </div>
        )}
      </>}
    </>
  );
}
