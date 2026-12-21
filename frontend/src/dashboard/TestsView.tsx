/* Test Runs: the Test & Execution Agent's screen (T-062), built from the Risk Analysis screen's parts: the same tab bar,
 * page head, stat tiles, cards, table rows and detail panel. Nothing is invented: every value is a Run Now press read
 * from /api/runs, its saved results and their evidence files.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useCan } from './access';
import { ApiError, api, evidenceUrl, traceViewerUrl, type TestResultItem, type TestRunSummary } from './api';
import { icons } from './icons';
import { keep, peek } from './cache';
import { Chip, type Link } from './connection';
import DraftsPanel from './DraftsPanel';
import TicketsPanel from './TicketsPanel';
import { ViewTabs } from './RiskView';
import { RiskBadge, ago } from './riskParts';
import { useToast } from './Toast';
import './test-runs.css';

type TestTab = 'runs' | 'results' | 'steps' | 'drafts' | 'tickets';
const TABS: [TestTab, string][] = [['runs', 'Test runs'], ['results', 'Results and evidence'], ['steps', 'Run steps'], ['drafts', 'Drafted tests'], ['tickets', 'Tickets']];
const POLL_MS = 3000;
const STATE: Record<TestRunSummary['state'], string> = {
  running: 'Running', results_ready: 'Results ready', failed: 'Could not run', interrupted: 'Interrupted' };
const STATE_CLS: Record<TestRunSummary['state'], string> = { running: 'running', results_ready: 'scored', failed: 'failed', interrupted: 'needs_human_review' };

// What a result is, in the tester's words: deployment pending is never shown as a failure
// anything but passed and skipped is a failure: timedOut and interrupted too (a second timeout is a real bug, D-020)
const failedStatus = (t: TestResultItem) => t.status !== 'passed' && t.status !== 'skipped';
const outcome = (t: TestResultItem) =>
  t.classification === 'deployment_pending' ? 'Deployment pending'
  : failedStatus(t) ? (t.classification === 'real_bug' ? 'Real bug' : t.classification === 'timeout' || t.status === 'timedOut' ? 'Timed out' : 'Failed')
  : t.status === 'passed' ? 'Passed' : 'Skipped';
const tone = (t: TestResultItem) =>
  t.classification === 'deployment_pending' ? 'pending' : failedStatus(t) ? 'fail' : t.status === 'passed' ? 'pass' : 'skip';
type Tone = ReturnType<typeof tone>;
const TONES: [Tone, string][] = [['pass', 'passed'], ['fail', 'failed'], ['pending', 'not deployed'], ['skip', 'skipped']];

const took = (ms: number) => ms < 1000 ? `${Math.round(ms)} ms` : ms < 60_000 ? `${(ms / 1000).toFixed(1)} s`
  : `${Math.floor(ms / 60_000)}m ${String(Math.floor(ms % 60_000 / 1000)).padStart(2, '0')}s`;
const ranFor = (r: TestRunSummary) => r.created_at && r.finished_at ? took(Date.parse(r.finished_at) - Date.parse(r.created_at)) : '—';

// How a run went at a glance: one bar split by outcome, and the numbers in words
function Outcomes({ n }: { n: Record<Tone, number> }) {
  const shown = TONES.filter(([t]) => n[t] > 0);
  if (!shown.length) return <span className="muted">No results</span>;
  return (
    <div className="tr-out">
      <div className="tr-bar" aria-hidden="true">{shown.map(([t]) => <i key={t} className={t} style={{ flexGrow: n[t] }}></i>)}</div>
      <div className="tr-key">{shown.map(([t, label]) => <span key={t} className={t}><b>{n[t]}</b> {label}</span>)}</div>
    </div>
  );
}

// "Expected: x" and "Received: y" from Playwright's own error, side by side. Nothing when the error has no such lines.
function Compare({ error }: { error: string }) {
  const line = (name: string) => new RegExp(`^\\s*${name}(?: string| pattern| substring)?:\\s*(.+)$`, 'm').exec(error)?.[1];
  const expected = line('Expected'), received = line('Received');
  if (!expected || !received) return null;
  return (
    <dl className="tr-compare">
      <div><dt>Expected</dt><dd>{expected}</dd></div>
      <div className="bad"><dt>Received</dt><dd>{received}</dd></div>
    </dl>
  );
}

const ORDER = { fail: 0, pending: 1, pass: 2, skip: 3 };
const BADGE = { fail: 'high', pending: 'med', pass: 'low', skip: 'none' };  // the risk badges' colours

function EvidenceText({ runId, path }: { runId: string; path: string }) {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    api.evidenceText(runId, path).then(setText).catch(e => setText(e instanceof ApiError ? e.message : 'Could not read the evidence'));
  }, [runId, path]);
  return <pre className="ev-log">{text ?? 'Loading…'}</pre>;
}

// One result opened: its error, screenshots, logs and trace. Only files the server saved for it are listed.
function Evidence({ runId, t }: { runId: string; t: TestResultItem }) {
  const of = (kind: string) => t.evidence.filter(e => e.kind === kind);
  return (
    <tr><td className="rdetail" colSpan={5}><div className="rdetail-in">
      {t.note && <p className="muted">{t.note}</p>}
      {t.error && <Compare error={t.error} />}
      {t.error && <pre className="ev-log ev-error">{t.error}</pre>}
      {of('screenshot').length > 0 && <div className="tr-shots">{of('screenshot').map(e => (
        <a key={e.path} href={evidenceUrl(runId, e.path)} target="_blank" rel="noopener noreferrer">
          <img className="ev-shot" src={evidenceUrl(runId, e.path)} alt={`Screenshot of ${t.title}`} loading="lazy" />
        </a>
      ))}</div>}
      {['console', 'network'].flatMap(kind => of(kind).map(e => (
        <details key={e.path} className="ev-block">
          <summary>{kind === 'console' ? 'Console log' : 'Network log'} <span className="muted">secrets hidden</span></summary>
          <EvidenceText runId={runId} path={e.path} />
        </details>
      )))}
      <div className="rmeta">
        {of('trace').map(e => <span key={e.path}>
          <a className="btn ghost sm" href={traceViewerUrl(runId, e.path)} target="_blank" rel="noopener noreferrer">Open trace (not redacted)</a>{' '}
          <a className="btn ghost sm" href={evidenceUrl(runId, e.path)} download>Download trace (not redacted)</a>
        </span>)}
        <span className="muted">{t.file}:{t.line} · {t.attempts > 1 ? `${t.attempts} tries · ` : ''}{took(t.duration_ms)}</span>
        {!t.evidence.length && <span className="muted">No evidence was saved for this {t.status === 'passed' ? 'passing ' : ''}test.</span>}
      </div>
    </div></td></tr>
  );
}

function Steps({ run }: { run: TestRunSummary }) {
  const last = run.steps[run.steps.length - 1];
  return (
    <section className={'live-run' + (run.state === 'running' ? '' : ' done ' + (last?.level ?? 'info'))} aria-label={`Run Now steps for pull request ${run.pr_number}`}>
      <header className="live-head">
        <b>PR #{run.pr_number}</b>
        <span className="live-status">
          {run.state === 'running' && <i className="live-dot" aria-hidden="true"></i>}
          {STATE[run.state]}{run.created_at ? ` · pressed ${ago(run.created_at)}` : ''}
        </span>
      </header>
      {run.steps.length ? (
        <ol className="live-steps">
          {run.steps.map((s, i) => <li key={s.at + i} className={s.level + (run.state === 'running' && i === run.steps.length - 1 ? ' current' : '')}>{s.text}</li>)}
        </ol>
      ) : <p className="muted">{run.state === 'running' ? 'Starting' : 'Steps are kept while the server runs; this run’s saved results are under Results and evidence.'}</p>}
    </section>
  );
}

export default function TestsView({ hidden, link, onGoConnect }: { hidden: boolean; link: Link | null; onGoConnect: () => void }) {
  const toast = useToast();
  const can = useCan();
  const [runs, setRuns] = useState<TestRunSummary[] | null>(() => peek<TestRunSummary[]>('runs') ?? null);
  const [tab, setTab] = useState<TestTab>(() => peek<TestTab>('testTab') ?? 'runs');
  const go = (next: TestTab) => setTab(keep('testTab', next));
  const [pick, setPick] = useState<number | null>(null);    // the press shown under Results and Run steps
  const [open, setOpen] = useState<string | null>(null);    // the result opened, run_id + test_id
  const [only, setOnly] = useState<Tone | 'all'>('all');   // the outcome picked above the results
  const [prNumber, setPrNumber] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  // filters: the runs list by text, risk, outcome and time; the results by text (and by outcome, above the table)
  const [query, setQuery] = useState('');
  const [risk, setRisk] = useState<'all' | 'High' | 'Medium' | 'Low'>('all');
  const [has, setHas] = useState<'all' | 'real_bug' | 'failed' | 'pending' | 'clean'>('all');
  const [order, setOrder] = useState<'new' | 'old'>('new');
  const [resultQuery, setResultQuery] = useState('');

  const load = useCallback(() => api.allRuns().then(r => { setRuns(keep('runs', r.items)); setFailed(false); })
    .catch(e => { if (!(e instanceof ApiError) || e.status !== 401) setFailed(true); }), []);
  // read again each time the page is shown: a run may have been started from Risk Analysis meanwhile
  useEffect(() => { if (!hidden && link) load(); }, [hidden, link, load]);
  const going = runs?.some(r => r.state === 'running') ?? false;
  useEffect(() => {
    if (hidden || !going) return;
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [hidden, going, load]);

  const shown = runs?.find(r => r.approval_id === pick) ?? runs?.[0] ?? null;
  const results = useMemo(() => (shown?.runs ?? []).flatMap(r => r.results.map(t => ({ runId: r.run_id, kind: r.kind, t })))
    .sort((a, b) => ORDER[tone(a.t)] - ORDER[tone(b.t)]), [shown]);
  const shownRuns = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/^#/, '');
    const list = (runs ?? []).filter(r =>
      (!q || String(r.pr_number) === q || (r.head_sha ?? '').startsWith(q) || STATE[r.state].toLowerCase().includes(q))
      && (risk === 'all' || r.risk_label === risk)
      && (has === 'all' || (has === 'real_bug' ? r.counts.real_bug > 0 : has === 'failed' ? r.counts.failed > 0
        : has === 'pending' ? r.counts.deployment_pending > 0
        : r.state === 'results_ready' && r.counts.failed === 0 && r.counts.deployment_pending === 0)));
    const at = (r: TestRunSummary) => (r.created_at ? Date.parse(r.created_at) : 0);
    return list.sort((a, b) => (order === 'new' ? at(b) - at(a) : at(a) - at(b)));
  }, [runs, query, risk, has, order]);

  if (!link) {
    return (
      <section hidden={hidden} className="lock-wrap">
        <article className="lock">
          <span className="lock-ico">{icons.integrations}</span>
          <h2>Connect a repository first</h2>
          <p>Test Runs runs the Test Library against staging for the pull requests of a connected repository.</p>
          <div><button className="btn" onClick={onGoConnect}>Go to Integrations</button></div>
        </article>
      </section>
    );
  }

  async function runNow() {
    const number = Number(prNumber.trim());
    if (!Number.isInteger(number) || number < 1) { toast('Enter the pull request number, for example 4'); return; }
    setBusy(true);
    try {
      const started = await api.runNow(number);
      await load();
      setPick(started.approval_id);
      setPrNumber('');
      go('steps');
    } catch (e) { toast((e instanceof ApiError ? e.message : 'Could not start the tests').slice(0, 200)); }
    finally { setBusy(false); }
  }

  const tally = { pass: 0, fail: 0, pending: 0, skip: 0 };
  for (const r of results) tally[tone(r.t)]++;
  const wanted = resultQuery.trim().toLowerCase();
  const listed = results.filter(({ t }) => (only === 'all' || tone(t) === only)
    && (!wanted || t.title.toLowerCase().includes(wanted) || t.file.toLowerCase().includes(wanted)));

  const sum = (key: keyof TestRunSummary['counts']) => (runs ?? []).reduce((n, r) => n + r.counts[key], 0);
  const tiles = [
    { label: 'Test runs', value: runs?.length ?? 0, cls: '', icon: icons.testRuns, sub: 'Run Now presses' },
    { label: 'Real bugs', value: sum('real_bug'), cls: 'high', icon: icons.alert, sub: 'go to the Report Agent' },
    { label: 'Deployment pending', value: sum('deployment_pending'), cls: 'med', icon: icons.bolt, sub: 'not on staging yet, not failures' },
    { label: 'Passed', value: sum('passed'), cls: 'low', icon: icons.library, sub: 'tests and requests' },
  ];
  const picker = runs && runs.length > 0 && (
    <select className="rg-select" aria-label="Test run" value={shown?.approval_id ?? ''} onChange={e => { setPick(Number(e.target.value)); setOnly('all'); }}>
      {runs.map(r => <option key={r.approval_id} value={r.approval_id}>PR #{r.pr_number} · {STATE[r.state]}{r.created_at ? ` · ${ago(r.created_at)}` : ''}</option>)}
    </select>
  );

  return (
    <section hidden={hidden} className="workspace risk test-runs">
      <ViewTabs tabs={can('view_bugs') ? TABS : TABS.filter(([t]) => t !== 'tickets')} label="Test Runs views" tab={tab} go={go} hidden={hidden} />

      <header className="rpage-head">
        <div>
          <h1>Test Runs</h1>
          <p className="lead">
            The Test Library runs on staging for a pull request of <b className="mono">{link.repo}</b> only when you press
            Run Now. Failures are classified; tests for pages not deployed yet are kept apart, never counted as failed.
          </p>
        </div>
        <div className="chips">
          <Chip on={going}>{going ? 'Tests running' : 'No run going'}</Chip>
          {failed && <Chip on={false}>Server not reachable</Chip>}
        </div>
      </header>

      <div className="rgrid rpanel" role="tabpanel" aria-label="Test runs" hidden={tab !== 'runs'}>
        <div className="risk-stats">
          {tiles.map(t => (
            <div key={t.label} className={'risk-stat rcard ' + t.cls}>
              <div className="risk-stat-label">{t.icon}{t.label}</div>
              <div className="risk-stat-value">{t.value}</div>
              <div className="risk-stat-sub">{t.sub}</div>
            </div>
          ))}
        </div>

        <section className="rcard" aria-label="Run the tests for a pull request">
          <h2 className="rcard-title">Run Now</h2>
          <div className="risk-ask">
            <input value={prNumber} onChange={e => setPrNumber(e.target.value.replace(/\D/g, '').slice(0, 7))}
                   onKeyDown={e => { if (e.key === 'Enter' && !busy && can('run_tests')) runNow(); }}
                   placeholder="PR #" aria-label="Pull request number to test" inputMode="numeric" disabled={busy} />
            <button className="btn" onClick={runNow} disabled={busy || !prNumber.trim() || !can('run_tests')}>{busy ? 'Starting…' : 'Run Now'}</button>
            <span className="hint">Runs the UI and API tests on staging for an analysed pull request. Nothing runs without this press.</span>
          </div>
        </section>

        <section className="rcard rtable" aria-label="Test runs">
          <div className="prs-head">
            <h2 className="rcard-title">Test runs</h2>
            <div className="prs-tools">
              <input className="prs-search" type="search" value={query} onChange={e => setQuery(e.target.value)}
                     placeholder="Search by PR number or commit" aria-label="Search test runs" />
              <select className="rg-select" aria-label="Risk" value={risk} onChange={e => setRisk(e.target.value as typeof risk)}>
                <option value="all">Any risk</option><option value="High">High risk</option>
                <option value="Medium">Medium risk</option><option value="Low">Low risk</option>
              </select>
              <select className="rg-select" aria-label="Outcome" value={has} onChange={e => setHas(e.target.value as typeof has)}>
                <option value="all">Any outcome</option><option value="real_bug">With real bugs</option>
                <option value="failed">With failures</option><option value="pending">With deployment pending</option>
                <option value="clean">All passed</option>
              </select>
              <select className="rg-select" aria-label="Order" value={order} onChange={e => setOrder(e.target.value as typeof order)}>
                <option value="new">Newest first</option><option value="old">Oldest first</option>
              </select>
            </div>
          </div>
          {!runs ? <div className="empty"><b>Loading</b>Reading the saved test runs.</div>
          : !runs.length ? <div className="empty"><b>No test runs yet</b>Press Run Now for an analysed pull request.</div>
          : !shownRuns.length ? <div className="empty"><b>No run matches</b>Change the search or the filters.</div>
          : (
            <div className="tablewrap">
              <table className="grid risk-grid">
                <thead><tr><th>Pull request</th><th>Risk</th><th>Status</th><th>Results</th><th>Took</th><th className="ract">Started</th></tr></thead>
                <tbody>
                  {shownRuns.map(r => (
                    <tr key={r.approval_id} className="risk-row" tabIndex={0}
                        onClick={() => { setPick(r.approval_id); setOnly('all'); go('results'); }}
                        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setPick(r.approval_id); setOnly('all'); go('results'); } }}>
                      <td><div className="rpr-title"><b>#{r.pr_number}</b>{r.head_sha ? <code>{r.head_sha.slice(0, 7)}</code> : null}</div></td>
                      <td><RiskBadge label={r.risk_label} /></td>
                      <td><span className={'rstate ' + STATE_CLS[r.state]}>{STATE[r.state]}</span>
                        {r.note && <div className={'rstate-note ' + (r.state === 'failed' ? 'error' : 'warn')} title={r.note}>{r.note}</div>}</td>
                      <td>{r.state === 'running' ? <span className="muted">Waiting for the tests</span>
                        : <Outcomes n={{ pass: r.counts.passed, fail: r.counts.failed, pending: r.counts.deployment_pending, skip: r.counts.skipped }} />}</td>
                      <td className="tr-num">{ranFor(r)}</td>
                      <td className="ract"><span className="muted">{ago(r.created_at)}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <div className="rcard rpanel" role="tabpanel" aria-label="Results and evidence" hidden={tab !== 'results'}>
        <div className="prs-head">
          <h2 className="rcard-title">Results and evidence</h2>
          <div className="prs-tools">
            <input className="prs-search" type="search" value={resultQuery} onChange={e => setResultQuery(e.target.value)}
                   placeholder="Search tests" aria-label="Search results" />
            {picker}
          </div>
        </div>
        {!shown ? <div className="empty"><b>No test runs yet</b>Press Run Now for an analysed pull request.</div>
        : !results.length ? <div className="empty"><b>{shown.state === 'running' ? 'Running' : 'No results'}</b>
            {shown.state === 'running' ? 'The results appear when the run ends. Its steps are under Run steps.' : shown.note ?? 'This run saved no results.'}</div>
        : (<>
          <div className="tr-sum">
            <div className="tr-rate"><b>{Math.round(tally.pass / results.length * 100)}%</b><span>of {results.length} tests passed</span></div>
            <Outcomes n={tally} />
            <div className="tr-only" role="group" aria-label="Show tests by outcome">
              <button type="button" aria-pressed={only === 'all'} onClick={() => setOnly('all')}>All</button>
              {TONES.filter(([t]) => tally[t] > 0).map(([t, label]) => (
                <button key={t} type="button" aria-pressed={only === t} onClick={() => setOnly(t)}>{label[0].toUpperCase() + label.slice(1)}</button>
              ))}
            </div>
          </div>
          <div className="tablewrap">
            <table className="grid risk-grid">
              <thead><tr><th>Test</th><th>Kind</th><th>Outcome</th><th>Took</th><th className="ract">Evidence</th></tr></thead>
              {listed.map(({ runId, kind, t }) => {
                const key = runId + t.test_id;
                const isOpen = open === key;
                return (
                  <tbody key={key}>
                    <tr className={`risk-row ${tone(t)}` + (isOpen ? ' open' : '')} tabIndex={0} aria-expanded={isOpen}
                        onClick={() => setOpen(isOpen ? null : key)}
                        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(isOpen ? null : key); } }}>
                      <td><div className="rpr-title">{t.title}</div><div className="rpr-meta">{t.file}</div></td>
                      <td><span className="tr-kind">{kind === 'newman' ? 'API' : 'UI'}</span></td>
                      <td><span className={'rbadge ' + BADGE[tone(t)]}><i></i>{outcome(t)}</span></td>
                      <td className="tr-num">{took(t.duration_ms)}</td>
                      <td className="ract muted">{t.evidence.length ? `${t.evidence.length} file${t.evidence.length === 1 ? '' : 's'}` : '—'}</td>
                    </tr>
                    {isOpen && <Evidence runId={runId} t={t} />}
                  </tbody>
                );
              })}
            </table>
          </div>
        </>)}
      </div>

      <div className="rcard rpanel" role="tabpanel" aria-label="Drafted tests" hidden={tab !== 'drafts'}>
        {tab === 'drafts' && <DraftsPanel prs={[...new Set((runs ?? []).map(r => r.pr_number))]} hidden={hidden} />}
      </div>

      <div className="rcard rpanel" role="tabpanel" aria-label="Tickets" hidden={tab !== 'tickets'}>
        {tab === 'tickets' && can('view_bugs') && <TicketsPanel hidden={hidden} />}
      </div>

      <div className="rcard rpanel" role="tabpanel" aria-label="Run steps" hidden={tab !== 'steps'}>
        <div className="prs-head">
          <h2 className="rcard-title">Run steps</h2>
          <div className="prs-tools">{picker}</div>
        </div>
        {shown ? <div className="live"><Steps run={shown} /></div>
          : <div className="empty"><b>No test runs yet</b>Press Run Now and its steps appear here as they happen.</div>}
      </div>
    </section>
  );
}
