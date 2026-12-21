/* T-096 Pull Requests section: every pull request of the connected repository, who opened it, its latest analysis.
 *
 * The list is the saved one (GET /api/analysis/repo-pulls), shown at once from the tab's cache and re-read from GitHub
 * in the background only when the server says it is stale. While the agents work on a pull request, the centre of
 * the section shows that run: every line under it is a real step from the live socket, nothing is scripted here.
 */
import { useEffect, useMemo, useRef, useState, type MutableRefObject } from 'react';
import { useCan } from './access';
import { ApiError, api, type Assessment, type LiveEvent, type RepoPull, type RepoPulls, type Stage, type TestRunSummary } from './api';
import { keep, peek } from './cache';
import { Detail, RiskBadge, ago, hue, initials, type Tab } from './riskParts';
import { useToast } from './Toast';
import AgentScene, { AgentStrip, agentOf, type AgentName } from './AgentScene';

// startedAt: when the run's first step happened. Fixed for the run's life (the kept messages are capped at 30, so the first
// kept message is not a stable name for the run): it keys the card and drives its clock.
export interface LiveRun { pr: number; messages: LiveEvent[]; done: boolean; finishedAt: number; startedAt: number }

const STATE: Record<RepoPull['state'], string> = { open: 'Open', closed: 'Closed', merged: 'Merged' };

// Initials, not GitHub's avatar image: the page loads nothing from GitHub itself (the CSP)
function Avatar({ pull }: { pull: RepoPull }) {
  return <span className="rpr-avatar" style={{ background: `hsl(${hue(pull.author)} 55% 45%)` }} aria-hidden="true">{initials(pull.author)}</span>;
}

const STAGE_ORDER: Stage[] = ['received', 'changes', 'history', 'ci', 'rules', 'model', 'manager', 'saved'];
const AGENT_TAG: Record<AgentName, string> = { manager: 'Manager', analysis: 'Analysis', test: 'Test' };
const HOLD_MS = 8000;   // T-089: a finished run stays on screen this long, showing its result, before it folds away
const FOLD_MS = 700;    // the fold animation, premium.css (.proc-wrap.leaving)

const clock = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
};

/** T-089: the runs to show in a processing card: every run going on, and a run that finished here a moment ago
 * (not one replayed after a reload), held for HOLD_MS with its result so the card never vanishes mid-glance. */
export function useShownRuns(live: LiveRun[]): { run: LiveRun; leaving: boolean; hide: () => void }[] {
  const [now, setNow] = useState(() => Date.now());
  const [hidden, setHidden] = useState<Set<string>>(() => new Set());
  const fresh = (r: LiveRun) => r.done && !r.messages[r.messages.length - 1]?.replay && Date.now() - r.finishedAt < HOLD_MS + FOLD_MS;
  const holding = live.some(fresh);
  useEffect(() => {  // tick while a finished run is held, so it folds and leaves on time
    if (!holding) return;
    const t = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(t);
  }, [holding]);
  const key = (r: LiveRun) => `${r.pr}:${r.startedAt}`;
  return live.filter(r => (!r.done || fresh(r)) && !hidden.has(key(r))).map(r => ({
    run: r,
    leaving: r.done && now - r.finishedAt >= HOLD_MS,
    hide: () => setHidden(h => new Set(h).add(key(r))),
  }));
}

// The run the agents are on right now, in the middle of the section. T-089: the working agent's own animation (CSS),
// chosen from the last real step; a progress bar over the real stages reached; a running clock; the log is real.
// When the run finishes the card shows its result for a moment, then folds away smoothly.
export function Processing({ run, title, result, leaving = false, onHide }:
  { run: LiveRun; title: string | null; result?: Assessment | null; leaving?: boolean; onHide?: () => void }) {
  const last = run.messages[run.messages.length - 1];
  const done = run.done;
  // how the run ended, from its last real step: approved and saved, saved for a human review, or stopped
  const outcome: 'ok' | 'review' | 'stopped' = last?.level === 'error' ? 'stopped' : last?.level === 'warn' ? 'review' : 'ok';
  const ok = outcome === 'ok';
  const agent = agentOf(last);
  const logRef = useRef<HTMLOListElement>(null);
  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: 'smooth' }); }, [run.messages.length]);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (done) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [done]);
  const started = run.startedAt;
  const elapsed = (done ? new Date(last.at).getTime() : now) - started;
  const reached = Math.max(0, ...run.messages.map(m => STAGE_ORDER.indexOf(m.stage)));
  const progress = done ? 1 : (reached + 1) / STAGE_ORDER.length;
  return (
    <div className={'proc-wrap' + (leaving ? ' leaving' : '')}>
      <section className={'proc rcard' + (done ? ' done' + (ok ? '' : ' ' + outcome) : '')} data-agent={done ? 'done' : agent}
               aria-label={done ? `Verixa finished pull request ${run.pr}` : `Verixa is analysing pull request ${run.pr}`}>
        <span className="proc-progress" aria-hidden="true"><i style={{ transform: `scaleX(${progress})` }}></i></span>
        <div className="proc-agent">
          <AgentScene agent={agent} done={done} outcome={outcome} />
        </div>
        <div className="proc-body">
          <div className="proc-top">
            <p className="proc-kicker">
              {done ? <i className={'proc-tick ' + outcome} aria-hidden="true"></i> : <i className="live-dot" aria-hidden="true"></i>}
              {!done ? `Analysing pull request #${run.pr}` : ok ? `Analysis complete · pull request #${run.pr}`
                : outcome === 'review' ? `Needs a human review · pull request #${run.pr}` : `Stopped · pull request #${run.pr}`}
            </p>
            <span className="proc-clock" title={done ? 'How long the run took' : 'Time since GitHub delivered it'}>{clock(elapsed)}</span>
            {done && onHide && <button className="proc-hide" onClick={onHide} aria-label={`Hide pull request ${run.pr}`}>Hide</button>}
          </div>
          {done ? (
            <div className="proc-result">
              {result?.risk_label ? <RiskBadge label={result.risk_label} /> : null}
              <span className="muted">{last?.text}</span>
            </div>
          ) : <AgentStrip agent={agent} />}
          <h2 className="proc-title">{title || 'Doing calculations…'}</h2>
          {!done && <p className="proc-now" role="status" aria-live="polite">{last?.text ?? 'Starting'}</p>}
          <p className="proc-log-head">Agent activity<span className={done ? 'off' : ''}>{done ? 'Done' : 'Live'}</span></p>
          <ol className="proc-log" ref={logRef} aria-label="Agent activity">
            {run.messages.map((m, i) => {
              const who = agentOf(m);
              return (
                <li key={m.at + m.event + i} className={m.level + (i === run.messages.length - 1 && !done ? ' current' : '')}>
                  <time>{new Date(m.at).toLocaleTimeString(undefined, { hour12: false })}</time>
                  <b className={'proc-who ' + who}>{AGENT_TAG[who]}</b><span>{m.text}</span>
                </li>
              );
            })}
          </ol>
        </div>
      </section>
    </div>
  );
}

/** T-089: a calm shimmer in the shape of the rows to come, instead of a bare "Loading". */
export function Skeleton({ rows = 4, label }: { rows?: number; label: string }) {
  return (
    <div className="skel" role="status" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skel-row" style={{ animationDelay: `${i * 90}ms` }}>
          <i className="skel-a"></i><i className="skel-b"></i><i className="skel-c"></i><i className="skel-d"></i>
        </div>
      ))}
    </div>
  );
}

// Finished runs, step by step, for a while after they end (moved here from the Overview in T-083)
function LivePanel({ runs, onClose }: { runs: LiveRun[]; onClose: (pr: number) => void }) {
  if (!runs.length) return null;
  return (
    <div className="live" aria-live="polite">
      {runs.map(run => {
        const last = run.messages[run.messages.length - 1];
        return (
          <section key={run.pr} className={'live-run' + (run.done ? ' done ' + last.level : '')}
                   aria-label={`Agents working on pull request ${run.pr}`}>
            <header className="live-head">
              <b>PR #{run.pr}</b>
              <span className="live-status">
                {!run.done && <i className="live-dot" aria-hidden="true"></i>}
                {run.done ? (last.level === 'ok' ? 'Finished' : last.level === 'error' ? 'Stopped' : 'Finished, check the result') : 'Agents are analysing'}
              </span>
              {run.done && <button className="live-close" onClick={() => onClose(run.pr)} aria-label={`Hide PR #${run.pr}`}>×</button>}
            </header>
            <ol className="live-steps">
              {run.messages.map((m, i) => (
                <li key={m.at + m.event + i} className={m.level + (!run.done && i === run.messages.length - 1 ? ' current' : '')}>
                  {m.text}
                </li>
              ))}
            </ol>
          </section>
        );
      })}
    </div>
  );
}

// T-046 gate 1: tests run on staging only after this click. Shows the newest run of the pull request and polls while it runs.
function RunNow({ pr }: { pr: number }) {
  const can = useCan();
  const [last, setLast] = useState<TestRunSummary | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [staging, setStaging] = useState<Awaited<ReturnType<typeof api.stagingStatus>> | null>(null);
  const checkStaging = () => api.stagingStatus(pr).then(setStaging).catch(() => setStaging(null));
  useEffect(() => { checkStaging(); }, [pr]);  // eslint-disable-line react-hooks/exhaustive-deps
  const load = () => api.testRuns(pr).then(r => setLast(r.items[0] ?? null))
    .catch(e => setError(e instanceof ApiError ? e.message : 'Could not read the test runs'));
  useEffect(() => { load(); }, [pr]);  // eslint-disable-line react-hooks/exhaustive-deps
  const running = busy || last?.state === 'running';
  useEffect(() => {
    if (last?.state !== 'running') return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [last?.state, pr]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function start() {
    setBusy(true); setError('');
    checkStaging();
    try { await api.runNow(pr); await load(); }
    catch (e) { setError(e instanceof ApiError ? e.message : 'Could not start the tests'); }
    finally { setBusy(false); }
  }
  const c = last?.counts;
  return (
    <tr className="runnow-row"><td className="rdetail" colSpan={5}><div className="rdetail-in runnow">
      <button className="btn sm" onClick={start} disabled={running || !can('run_tests')} aria-label={`Run Now: run the tests for pull request ${pr} on staging`}>
        {running ? 'Running…' : 'Run Now'}
      </button>
      <span className="runnow-status" role="status" aria-live="polite">
        {!last ? 'Tests have not run for this pull request. Nothing runs until you press Run Now.'
          : last.state === 'running' ? 'Running the UI and API tests on staging'
          : last.state === 'interrupted' ? 'The last run was cut off when the server stopped. Press Run Now to run again.'
          : last.state === 'failed' ? `The tests could not run: ${last.note ?? 'unknown reason'}`
          : `Last run ${last.finished_at ? ago(last.finished_at) : ''}: ${c!.passed} passed, ${c!.failed} failed (${c!.real_bug} real bug${c!.real_bug === 1 ? '' : 's'}), ${c!.deployment_pending} deployment pending, ${c!.skipped} skipped`}
      </span>
      {staging?.deployment === 'pending' && (
        <span className="warnbox" role="note">
          Staging runs commit <code>{staging.staging_commit?.slice(0, 7)}</code>, not this pull request's <code>{staging.head_sha?.slice(0, 7)}</code>, so every test would be deployment pending. Check out the pull request's branch, restart staging, then press Run Now.{' '}
          <button className="btn sm ghost" onClick={checkStaging}>Check again</button>
        </span>
      )}
      {staging?.deployment === 'deployed' && <span className="muted">Staging runs this pull request's commit <code>{staging.staging_commit?.slice(0, 7)}</code>.</span>}
      {last?.state === 'results_ready' && last.note && <span className="warnbox">Part of the run did not finish: {last.note}</span>}
      {error && <span className="warnbox" role="alert">{error}</span>}
    </div></td></tr>
  );
}

// T-085: analyse this pull request again through the same API as a webhook-free analysis. One request at a time per
// pull request: the button is off while this tab waits for it or while the agents are on it (live run), and the server
// refuses a second request (409) from another tab.
function ReAnalyze({ pr, working, onDone, quiet }: { pr: number; working: boolean; onDone: (row: Assessment) => Promise<void>;
                     quiet?: MutableRefObject<Map<number, number>> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function start() {
    setBusy(true); setError('');
    quiet?.current.set(pr, Infinity);  // D-025: this press reports its own result, so the run-finished toast stays quiet
    let row: Assessment;
    try { row = await api.analysePr(pr); }
    catch (e) {
      setError(e instanceof ApiError ? e.message.slice(0, 300) : 'The analysis could not be started'); setBusy(false);
      quiet?.current.set(pr, Date.now() + 10_000);
      return;
    }
    try { await onDone(row); }
    catch { setError('Analysed, but the list could not be refreshed. Reload the page to see the result'); }
    finally { setBusy(false); quiet?.current.set(pr, Date.now() + 10_000); }  // a socket message can trail the answer
  }
  const off = busy || working, can = useCan();
  return (
    <tr className="reanalyze-row"><td className="rdetail" colSpan={5}><div className="rdetail-in reanalyze">
      <button className="btn sm ghost" onClick={start} disabled={off || !can('run_analysis')} aria-label={`Re-Analyze pull request ${pr}`}>
        {off ? 'Analysing…' : 'Re-Analyze'}
      </button>
      <span className="reanalyze-status" role="status" aria-live="polite">
        {off ? 'The agents are reading the diff and scoring it again.' : 'Reads the newest commit from GitHub and scores it again.'}
      </span>
      {error && <span className="warnbox" role="alert">{error}</span>}
    </div></td></tr>
  );
}

interface Props {
  active: boolean;
  items: Assessment[];
  live: LiveRun[];
  onCloseRun: (pr: number) => void;
  onGo: (tab: Tab, analysisId?: number) => void;
  onAnalysed: (row: Assessment) => Promise<void>;
  quiet?: MutableRefObject<Map<number, number>>;  // D-025: pull requests Re-Analyzed here (RiskView's toast stays quiet)
}

// T-099: each branch's list is kept apart in the tab's cache, so switching back to a branch shows it at once
const cacheKey = (branch: string) => (branch ? `pulls:${branch}` : 'pulls');

export default function PullRequests({ active, items, live, onCloseRun, onGo, onAnalysed, quiet }: Props) {
  const [data, setData] = useState<RepoPulls | null>(() => peek<RepoPulls>('pulls') ?? null);
  const [error, setError] = useState('');
  const [syncing, setSyncing] = useState(false);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  const [branch, setBranch] = useState('');
  const branchNow = useRef('');  // the selection an answer must match, so a slow answer for another branch is not shown
  const [branches, setBranches] = useState<RepoPulls['branches']>(() => data?.branches ?? []);
  const toast = useToast();
  const can = useCan();
  const [analysing, setAnalysing] = useState<number | null>(null);  // T-089: a missed commit analysed from its notice
  // T-089: score one pull request now (the missed-commit notice); the live card shows the run as it goes. Inside a pull
  // request the same is Re-Analyze (T-085, D-025)
  async function analyseNow(number: number) {
    setAnalysing(number);
    try {
      await api.analysePr(number);  // the run-finished toast (RiskView) says how it went
    } catch (e) {
      toast((e instanceof ApiError ? e.message : 'The analysis could not be started').slice(0, 200));
    } finally {
      setAnalysing(null);
    }
  }

  const save = (next: RepoPulls) => {
    keep(cacheKey(next.branch ?? ''), next);
    setBranches(next.branches);
    if ((next.branch ?? '') === branchNow.current) { setData(next); setError(''); }
    return next;
  };
  function pickBranch(next: string) {
    branchNow.current = next;
    setBranch(next);
    setOpen(null);
    setData(peek<RepoPulls>(cacheKey(next)) ?? null);
    api.repoPulls(next).then(save)
      .catch(e => { if (branchNow.current === next) setError(e instanceof ApiError ? e.message : 'Could not load the pull requests'); });
  }
  async function refresh(force: boolean) {
    setSyncing(true);
    try { save(await api.syncPulls(force, branchNow.current)); }
    catch (e) { setError(e instanceof ApiError ? e.message : 'Could not read the pull requests from GitHub'); }
    finally { setSyncing(false); }
  }

  // First open: the saved list, then GitHub in the background only if that list is stale
  const started = useRef(false);
  useEffect(() => {
    if (!active || started.current) return;
    started.current = true;
    api.repoPulls(branchNow.current).then(next => { save(next); if (next.stale) refresh(false); })
      .catch(e => setError(e instanceof ApiError ? e.message : 'Could not load the pull requests'));
  }, [active]);  // eslint-disable-line react-hooks/exhaustive-deps

  // A delivery saves its pull request before the agents start, and a finished run has a new analysis: read the list again
  const runKey = live.map(r => `${r.pr}:${r.done}`).join(',');
  const seenRuns = useRef(runKey);
  useEffect(() => {
    if (!started.current || runKey === seenRuns.current) return;
    seenRuns.current = runKey;
    api.repoPulls(branchNow.current).then(save).catch(() => {});
  }, [runKey]);  // eslint-disable-line react-hooks/exhaustive-deps

  // the newest analysis per pull request (the feed is newest first, and a Map keeps the last value set)
  const byNumber = useMemo(() => new Map([...items].reverse().map(a => [a.pr_number, a])), [items]);
  const rows = useMemo(() => {
    const words = q.trim().toLowerCase().replace(/^#/, '');
    const all = data?.items ?? [];
    return words ? all.filter(p => `${p.number} ${p.title ?? ''} ${p.author ?? ''}`.toLowerCase().includes(words)) : all;
  }, [data, q]);
  // T-089's card while the agents work; D-025: once finished the run is in the list below (T-083), not held here too
  const shown = useShownRuns(live).filter(s => !s.run.done);
  const running = live.filter(r => !r.done);  // T-085: Re-Analyze is off while the agents are on that pull request
  // T-089: open pull requests whose newest commit (from GitHub's list) Verixa never analysed, pushed between 3 minutes and a
  // day ago. A delivery is analysed within seconds, so these mean GitHub's deliveries are not reaching this server.
  const missed = useMemo(() => (data?.items ?? []).filter(p => {
    const age = p.updated_at ? Date.now() - Date.parse(p.updated_at) : NaN;
    return p.state === 'open' && !!p.head_sha && age > 3 * 60_000 && age < 86_400_000
      && !items.some(a => a.pr_number === p.number && a.head_sha === p.head_sha) && !live.some(r => r.pr === p.number && !r.done);
  }), [data, items, live]);

  return (
    <div className="rgrid">
      {shown.map(({ run, leaving, hide }) => (
        <Processing key={run.pr + ':' + run.startedAt} run={run} leaving={leaving} onHide={hide} result={byNumber.get(run.pr) ?? null}
                    title={data?.items.find(p => p.number === run.pr)?.title ?? byNumber.get(run.pr)?.title ?? null} />
      ))}
      {/* D-025: a finished run moves straight here (with its result), so it is never shown twice */}
      <LivePanel runs={live.filter(r => r.done)} onClose={onCloseRun} />

      <section className="rcard rtable" aria-label="Pull Requests on GitHub">
        <div className="prs-head">
          <h2 className="rcard-title">Pull Requests</h2>
          <div className="prs-tools">
            <select className="rg-select prs-branch-pick" aria-label="Branch" value={branch} onChange={e => pickBranch(e.target.value)}>
              <option value="">All branches</option>
              {branches.map(b => <option key={b.name} value={b.name}>{b.name} · {b.pulls} PR{b.pulls === 1 ? '' : 's'}</option>)}
            </select>
            <input type="search" className="prs-search" value={q} onChange={e => setQ(e.target.value)}
                   placeholder="Search by number, title or author" aria-label="Search pull requests" />
            <button className="btn ghost sm" onClick={() => refresh(true)} disabled={syncing}>
              {syncing ? 'Checking GitHub…' : 'Refresh from GitHub'}
            </button>
          </div>
          <p className="muted prs-sub" role="status">
            {data?.listed_at ? `Listed from GitHub ${ago(data.listed_at)}` : syncing ? 'Reading the list from GitHub' : ''}
          </p>
        </div>
        {error && <div className="warnbox prs-warn" role="alert">{error}</div>}
        {missed.length > 0 && (
          <div className="prs-missed" role="status">
            <span className="prs-missed-ico" aria-hidden="true">!</span>
            <div>
              <b>GitHub has {missed.length === 1 ? 'a commit' : `${missed.length} commits`} Verixa did not receive</b>
              <span>{missed.slice(0, 3).map(p => `#${p.number}`).join(', ')}{missed.length > 3 ? ' and more' : ''}: pushed on GitHub, never
                analysed here. The webhook may be sending to an old address. Reconnect the repository in Integrations, or analyse it now.</span>
            </div>
            <button className="btn sm" disabled={analysing !== null || !can('run_analysis')} onClick={() => analyseNow(missed[0].number)}>
              {analysing === missed[0].number ? 'Analysing…' : `Analyse #${missed[0].number}`}
            </button>
          </div>
        )}

        {!data && error ? null : !data ? (
          <Skeleton rows={5} label="Reading the saved pull requests" />
        ) : !data.items.length && branch ? (
          <div className="empty"><b>No pull requests on {branch}</b>No saved pull request comes from or goes into this branch.</div>
        ) : !data.items.length ? (
          <div className="empty"><b>No pull requests yet</b>{syncing ? 'Reading them from GitHub.' : 'Open one on GitHub and it appears here.'}</div>
        ) : !rows.length ? (
          <div className="empty"><b>No match</b>No pull request matches “{q.trim()}”.</div>
        ) : (
          <div className="tablewrap">
            <table className="grid risk-grid prs-grid">
              <thead>
                <tr><th>Pull request</th><th>Author</th><th>Risk</th><th>Status</th><th className="ract">Updated</th></tr>
              </thead>
              {rows.map(p => {
                const a = byNumber.get(p.number);
                const isOpen = open === p.number;
                return (
                  <tbody key={p.number}>
                    <tr className={'risk-row' + (isOpen ? ' open' : '')} tabIndex={0} aria-expanded={isOpen}
                        onClick={() => setOpen(isOpen ? null : p.number)}
                        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(isOpen ? null : p.number); } }}>
                      <td>
                        <div className="rpr-title"><b>#{p.number}</b>{p.title || 'Untitled pull request'}</div>
                        <div className="rpr-meta">
                          {p.draft ? 'draft · ' : ''}{p.head_sha ? <code>{p.head_sha.slice(0, 7)}</code> : null}
                          {p.head_ref && p.base_ref && (
                            <span className="prs-branches" aria-label={`from branch ${p.head_ref} into ${p.base_ref}`}>
                              <code className={'prs-ref' + (p.head_ref === branch ? ' on' : '')} title="Source branch">{p.head_ref}</code>
                              <span aria-hidden="true">→</span>
                              <code className={'prs-ref' + (p.base_ref === branch ? ' on' : '')} title="Target branch">{p.base_ref}</code>
                            </span>
                          )}
                        </div>
                      </td>
                      <td><div className="rpr"><Avatar pull={p} /><span className="prs-author">{p.author ?? 'unknown'}</span></div></td>
                      <td>{a ? <RiskBadge label={a.risk_label} /> : <span className="muted">Not analysed</span>}</td>
                      <td><span className={'prs-state ' + p.state}>{STATE[p.state]}</span></td>
                      <td className="ract"><span className="muted">{ago(p.updated_at)}</span></td>
                    </tr>
                    {isOpen && <ReAnalyze pr={p.number} working={running.some(r => r.pr === p.number)} quiet={quiet}
                                          onDone={async row => { await onAnalysed(row); api.repoPulls(branchNow.current).then(save).catch(() => {}); }} />}
                    {isOpen && a && (a.state === 'scored' || a.state === 'needs_human_review') && <RunNow pr={p.number} />}
                    {isOpen && (a ? <Detail row={a} history={items.filter(r => r.pr_number === p.number)} onGo={tab => onGo(tab, a.id)} /> : (
                      <tr><td className="rdetail" colSpan={5}><div className="rdetail-in">
                        <p className="muted">Verixa has not analysed this pull request. It is analysed when GitHub delivers a push to it, or with Re-Analyze above.</p>
                        <div className="rmeta">
                          {p.created_at && <span className="muted">opened {ago(p.created_at)} by {p.author ?? 'unknown'}</span>}
                          {p.url && <a className="btn ghost sm" href={p.url} target="_blank" rel="noopener noreferrer">Open on GitHub</a>}
                        </div>
                      </div></td></tr>
                    ))}
                  </tbody>
                );
              })}
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
