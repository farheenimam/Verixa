/* T-038 Live runs and logs (prompt §8 C/D), the approved prototype's layout on real data.
 * A run in progress comes from the live socket (RiskView passes it in); finished runs come from
 * GET /api/analysis/pull-requests/{id}/log, which reads the saved trace log. A stage is marked done only when
 * a step of that stage has arrived. Checks, risks and the decision are the saved assessment's own fields.
 */
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { keep, peek } from './cache';
import { ApiError, api, type Assessment, type LiveEvent, type PastRun, type Stage } from './api';
import { Glyph, latestPerPr } from './RiskCharts';
import { plainFactor } from './riskParts';
import './premium.css';  // T-089, after risk-views.css (RiskGraph is imported first) so its rules refine those
import './overview.css';  // T-089, the Overview's reference layout, after premium.css
import './processing.css';  // T-089, the live processing card, white logs in the light theme; loaded last

const STAGES: [string, Stage][] = [['Received', 'received'], ['Read changes', 'changes'], ['Defect history', 'history'], ['CI', 'ci'],
  ['Rules', 'rules'], ['Model', 'model'], ['Manager', 'manager'], ['Saved', 'saved']];
const GROUPS: Record<string, Stage[] | null> = { All: null, GitHub: ['received', 'changes', 'history', 'ci'], Rules: ['rules'],
  Model: ['model'], Manager: ['manager', 'saved'] };
const STAGE_MS = 900;  // T-089: one stage after another, unhurried; matches --stagger in premium.css
const time = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour12: false }) : '');

// T-083: d done, c current, w waiting (only while a run is going), x went wrong, n skipped or not run
type StepCls = 'd' | 'c' | 'w' | 'x' | 'n';
const STEP_WORD: Record<StepCls, string> = { d: 'done', c: 'in progress', w: 'waiting', x: 'failed', n: 'skipped' };
// A step that failed. One model not answering is not a failure while the next one is tried.
const wentWrong = (m: LiveEvent) => m.level === 'error' || (/_failed$/.test(m.event) && m.event !== 'analysis.model_failed');

function stageState(key: Stage, shown: LiveEvent[], now: Stage | null | undefined, running: boolean): { cls: StepCls; status: string; note: string | null } {
  const steps = shown.filter(m => m.stage === key);
  const last = steps[steps.length - 1];
  // the latest step of the stage decides: a failure that a later attempt got past is not shown as failed
  if (last && wentWrong(last)) return { cls: 'x', status: time(last.at), note: last.text };
  if (key === now) return { cls: 'c', status: time(steps[0]?.at ?? null), note: null };
  if (key === 'history' && steps.length && steps.every(m => m.event === 'github.defects_none'))
    return { cls: 'n', status: time(steps[0].at), note: null };  // nothing to look up: not a step that is missing
  if (steps.length) return { cls: 'd', status: time(steps[0].at), note: null };
  if (running) return { cls: 'w', status: 'waiting', note: null };
  return { cls: 'n', status: 'not run', note: null };  // a finished run with no step here: skipped, never "waiting"
}

/** T-099: what the saved analysis knows about the module's past defects. Kept apart from the stage's run status:
 * a pull request with no history is a result ("No defect history"), not a stage that is still waiting. */
function historyOf(a: Assessment): string | null {
  if (a.defect_history === 'found') return `${a.past_defects} past defect${a.past_defects === 1 ? '' : 's'}`;
  if (a.defect_history === 'none') return 'No defect history';
  if (a.defect_history === 'unknown') return 'History unknown';
  return null;  // still being analysed
}

export default function RiskLive({ items, live, pick, active }: { items: Assessment[]; live: { pr: number; messages: LiveEvent[]; done: boolean; startedAt: number }[]; pick: number | null; active: boolean }) {
  const prs = useMemo(() => latestPerPr(items), [items]);
  const [id, setId] = useState<number | null>(pick ?? prs[0]?.id ?? null);
  const [past, setPast] = useState<PastRun[] | null>(null);
  const [error, setError] = useState('');
  const [runIx, setRunIx] = useState(0);
  const [filter, setFilter] = useState('All');
  const row = prs.find(p => p.id === id) ?? null;
  const current = live.find(r => r.pr === row?.pr_number);

  useEffect(() => { if (pick) setId(pick); }, [pick]);
  // T-096: the view is mounted before the feed arrives, so pick the newest pull request once there is one
  useEffect(() => { if (id === null && prs.length) setId(prs[0].id); }, [id, prs]);
  // T-089: a run that starts on the live socket is followed once, so its stages fill in as the steps arrive.
  // Picking another pull request afterwards is kept; the same run never takes the view back.
  const followed = useRef(new Set<string>());
  useEffect(() => {
    for (const r of live) {
      const k = `${r.pr}:${r.startedAt}`;
      if (r.done || followed.current.has(k)) continue;
      const target = prs.find(p => p.pr_number === r.pr);
      if (!target) continue;  // its row comes with the next feed read, and this runs again then
      followed.current.add(k);
      setId(target.id);
      setRunIx(0);
    }
  }, [live, prs]);
  // T-096: the saved log is read when the view is first shown for this analysis, then kept. It is read again only when
  // a run of this pull request finishes, quietly, with the kept log on screen meanwhile.
  const read = useRef('');
  const [pastFor, setPastFor] = useState('');  // T-089: which read the saved log on screen answers
  useEffect(() => {
    if (!id || !active) return;
    const key = `${id}:${current?.done ? 'after-run' : ''}`;
    if (read.current === key) return;
    const first = !read.current.startsWith(`${id}:`);
    read.current = key;
    const hit = peek<PastRun[]>(`log:${id}`);
    if (first) { setError(''); setRunIx(0); setPast(hit ?? null); }
    if (hit && first && !current?.done) return;
    let on = true;
    api.prLog(id).then(d => { if (on) { setPast(keep(`log:${id}`, d.runs)); setPastFor(key); } })
      .catch(e => on && setError(e instanceof ApiError ? e.message : 'Could not read the saved log'));
    return () => { on = false; };
  }, [id, active, current?.done]);
  // T-089: a run that just finished on the socket stays on screen, at the same place, until the saved log includes it
  const justDone = !!current?.done && pastFor !== `${id}:after-run`;
  const [intro, setIntro] = useState(true);  // the stages fill in one after another when a run is first shown

  // the sequence plays again each time the tab is opened, and for each pull request or run picked
  const [opened, setOpened] = useState(0);
  useEffect(() => { if (active) setOpened(n => n + 1); }, [active]);
  const runKey = `${id}:${Math.min(runIx, Math.max((past?.length ?? 0) - 1, 0))}:${opened}`;
  useEffect(() => {
    setIntro(true);
    const t = window.setTimeout(() => setIntro(false), STAGES.length * STAGE_MS + 900);
    return () => window.clearTimeout(t);
  }, [runKey]);

  if (!prs.length) return <div className="empty"><b>No pull requests analysed yet</b>Runs and their logs show here once a pull request is analysed.</div>;

  const runs: { label: string; messages: LiveEvent[]; done: boolean; id: string | null }[] = [
    ...(current && (!current.done || justDone) ? [{ label: current.done ? 'latest run' : 'current run', messages: current.messages, done: current.done,
                                                    id: current.messages.find(m => m.run_id)?.run_id ?? null }] : []),
    ...(past ?? []).map(r => ({ label: `run ${(r.run_id ?? '').slice(0, 4) || '—'} · ${r.started ? new Date(r.started).toLocaleString() : ''}`,
                                messages: r.messages, done: true, id: r.run_id })),
  ];
  const run = runs[Math.min(runIx, runs.length - 1)] ?? null;
  const shown = run?.messages ?? [];
  const seen: Partial<Record<Stage, string>> = {};
  shown.forEach(m => { if (m.stage && !(m.stage in seen)) seen[m.stage] = m.at; });
  // T-089: a run that has any step was received. A saved run can lack its delivery step (the delivery is logged before the
  // run has an id), so Received takes the run's first step and its time instead of showing "not logged".
  if (shown.length && !seen.received) seen.received = shown[0].at;
  const last = shown[shown.length - 1];
  const now = run && !run.done ? last?.stage : null;
  const rules = !!seen.rules || ((!run || run.done) && !!row?.risk_factors.length);  // a saved result has its checks even when its log is gone
  const list = shown.filter(m => !GROUPS[filter] || GROUPS[filter]!.includes(m.stage));
  const errorsMsg = row?.errors.join(' · ');
  const history = row && (!run || run.done) ? historyOf(row) : null;  // during a run the saved row is the previous one
  const running = !!run && !run.done;
  // T-089: how far the run has got, for the track: the furthest stage that has a step (or is running now)
  const reach = Math.max(0, ...STAGES.map(([, key], i) => (key in seen || key === now ? i : 0)));
  // Defect history and CI count as covered only when their step found something to read: past fixes, or CI checks.
  // A step that says there was nothing (no history, no checks, the lookup failed) leaves the stage grey.
  const covered = (key: Stage) => {
    const steps = shown.filter(m => m.stage === key);
    if (key === 'history') return steps.some(m => m.event === 'github.defects_read' && !/: 0 found$/.test(m.text));
    if (key === 'ci') return steps.some(m => m.event.startsWith('ci.') ||
                                         (m.event === 'github.ci_read' && !/no checks run|still running/.test(m.text)));
    return true;
  };
  // One set of stage signs (merge of T-083 and T-089, D-025): T-083's stageState decides done, current, waiting, failed
  // (red, with its message) and skipped; T-089 then greys Defect history and CI when they had nothing to cover, or when
  // a run with steps went past them without one. Grey is always n ("not covered"), never x, which stays a failure.
  const view = STAGES.map(([name, key], i) => {
    let { cls, status, note } = stageState(key, shown, now, running);
    if (key === 'received' && cls === 'n' && shown.length) ({ cls, status } = { cls: 'd', status: time(seen.received ?? null) });
    const optional = key === 'history' || key === 'ci';
    const passed = cls === 'w' && reach > i;  // the run is past this stage and it sent nothing
    // a done stage turns grey only once the run is over: while it goes, a lookup that ran is done (T-099)
    if (optional && shown.length && cls !== 'x' && cls !== 'c' && (cls === 'n' || passed || (cls === 'd' && !running && !covered(key)))) {
      cls = 'n';
      status = 'not covered';
    }
    // a stage that reported (or was passed over by a run with steps) gets its line on the track
    const reported = cls !== 'w' && !(cls === 'n' && !shown.length);
    return { name, key, i, cls, status, note, reported };
  });

  return (
    <div className="rlive">
      <div className="rg-head">
        <p className="muted" role="status" aria-atomic="true">
          {run && !run.done ? `Now: ${last?.text ?? 'starting'}.` : row ? `PR #${row.pr_number} · ${row.title || 'Untitled pull request'}` : ''}
        </p>
        <div className="rg-tools">
          <select className="rg-select" aria-label="Pull request" value={id ?? ''} onChange={e => setId(Number(e.target.value))}>
            {prs.map(p => <option key={p.id} value={p.id}>#{p.pr_number} · {p.title || 'Untitled'}</option>)}
          </select>
          {runs.length > 0 && (
            <select className="rg-select" aria-label="Run" value={Math.min(runIx, runs.length - 1)} onChange={e => setRunIx(Number(e.target.value))}>
              {runs.map((r, i) => <option key={i} value={i}>{r.label}</option>)}
            </select>
          )}
          <span className="pill"><i className={'dot' + (run && !run.done ? ' busy' : '')}></i>{run && !run.done ? 'Analysing' : 'Finished'}</span>
        </div>
      </div>

      <section className="rchart">
        <header><h2>Analysis stages</h2><span>{running ? 'live from the server: each stage turns green as its step arrives'
                                                      : 'a stage completes only when its step arrives from the server'}</span></header>
        {/* T-089: one stage after another: the line runs to the next stage, then that stage turns green. No green line
            touches a skipped or not covered stage (T-083): the lines into and out of it are grey; a line into a stage
            that went wrong is red. */}
        <div className={'stepper-wrap' + (running ? ' running' : '') + (intro ? ' intro' : '')}>
          <span key={'segs:' + runKey} className="stepper-segs" aria-hidden="true">
            {view.slice(1).map(v => (
              <i key={v.key} className={'stepper-seg' + (v.reported ? ' on' : '') + (v.reported && (view[v.i - 1].cls === 'n' || v.cls === 'n') ? ' grey' : '')
                                         + (v.cls === 'x' ? ' bad' : '')}
                 style={{ '--i': v.i - 1, left: `${((v.i - 0.5) / STAGES.length) * 100}%`, width: `${100 / STAGES.length}%` } as CSSProperties}><b></b></i>
            ))}
          </span>
        <ol key={'steps:' + runKey} className="stepper">
          {view.map(({ name, key, i, cls, status, note }) => {
            return (
              <li key={key} className={'step ' + cls} style={{ '--i': i } as CSSProperties} aria-current={cls === 'c' ? 'step' : undefined}
                  aria-label={`${name}: ${status === 'not covered' ? 'not covered' : STEP_WORD[cls]}${note ? `, ${note}` : ''}`}
                  title={status === 'not covered' ? `${name}: reported, nothing to cover` : undefined}>
                <span className="b" aria-hidden="true">
                  {cls === 'd' && <svg viewBox="0 0 24 24"><path d="M5 12l5 5 9-10" /></svg>}
                  {cls === 'x' && <svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17" /></svg>}
                  {cls === 'n' && <svg viewBox="0 0 24 24"><path d="M7 12h10" /></svg>}
                </span>
                <span className="n">{name}</span><span className="t">{status}</span>
                {note && <span className="e" title={note}>{note}</span>}
                {key === 'history' && history && (
                  <span className={'h ' + row!.defect_history} title={row!.module ? `Module: ${row!.module}` : undefined}
                        aria-label={`Defect history: ${history}${row!.defect_history === 'found' && row!.module ? ` in ${row!.module}` : ''}`}>{history}</span>
                )}
              </li>
            );
          })}
        </ol>
        </div>
      </section>

      <div className="livegrid">
        <section className={'rchart flush' + (run && !run.done ? ' running' : '')}>
          <header>
            <h2>Log {run?.id && <span className="mono muted">· run {run.id.slice(0, 4)}</span>}</h2>
            <div className="seg" role="group" aria-label="Filter log">
              {Object.keys(GROUPS).map(k => <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>{k}</button>)}
            </div>
          </header>
          <div className="console" aria-live="off">
            {error ? <p className="console-note">{error}</p>
              : !past && !current ? <p className="console-note">Reading the saved log</p>
              : !shown.length ? <p className="console-note">No saved steps for this pull request. The trace log keeps the most recent runs only.</p>
              : list.map((m, i) => (
                <div key={m.at + m.event + i} className={'rl-line ' + m.level}>
                  <time>{time(m.at)}</time><span className={'rl-tag ' + m.stage}>{m.stage}</span><span className="rl-text">{m.text}</span>
                </div>
              ))}
            {run && !run.done && <div className="rl-line"><span></span><span></span><span className="cursor" aria-hidden="true"></span></div>}
          </div>
        </section>

        <section className="rchart flush">
            <header><h2>Rules and checks</h2>{rules && row?.risk_label && <span className="mono">{row.risk_label}</span>}</header>
            {rules && row?.risk_factors.length ? (
              <ul className="checks">{row.risk_factors.map((f, i) => <li key={i}><i className="cdot" aria-hidden="true"></i><span>{plainFactor(f)}</span></li>)}</ul>
            ) : <div className="pending">Waiting for the rules stage. Nothing shows until it reports.</div>}
          </section>
      </div>

      {/* T-098: the result and the tests share one row under the log, so nothing waits below an empty column */}
      <div className="liveres">
          <section className="rchart">
            <header><h2>Result and decision</h2></header>
            {run && !run.done ? (
              <div className="decision wait"><b>Waiting for the Manager agent</b><span>Shown when the result is saved.</span></div>
            ) : row?.state === 'scored' && row.risk_label ? (
              <div className={'decision ' + row.risk_label.toLowerCase()}>
                <span className="muted">Decision</span>
                <b><Glyph label={row.risk_label} /> {row.risk_label === 'Low' ? 'Routine change' : 'Test before merging'}</b>
                <span>{row.risk_label} risk. The Manager agent approved the analysis on attempt {row.attempts} of 3.
                  {row.test_areas.length ? ` Run the ${row.test_areas.length} suggested test area${row.test_areas.length === 1 ? '' : 's'} first.` : ''}</span>
              </div>
            ) : row?.state === 'needs_human_review' ? (
              <div className="decision medium"><b>Needs a human review</b><span>The Manager agent did not approve the output after {row.attempts} attempt{row.attempts === 1 ? '' : 's'}. {errorsMsg}</span></div>
            ) : row?.state === 'failed' ? (
              <div className="decision high"><b>The analysis could not finish</b><span>{errorsMsg}</span></div>
            ) : <div className="decision wait"><b>Not decided yet</b><span>{row?.state}</span></div>}
          </section>

          <section className="rchart">
            <header><h2>Tests</h2></header>
            {!!row?.test_areas.length && <div className="rl-chips">{row.test_areas.map((t, i) => <span key={i} className="tchip">{t}</span>)}</div>}
            <div className="pending">Nothing runs until you press Run Now on the Test Runs page. Results and evidence appear there.</div>
          </section>
      </div>
    </div>
  );
}
