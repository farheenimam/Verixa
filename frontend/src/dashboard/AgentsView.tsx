/* T-086 Agent Workflow: one pull request's way through Verixa's agents and the three human gates, drawn as a tilted
 * CSS 3D pipeline (no libraries). Every stage comes from /api/workflow, which reads only what the agents and people
 * recorded; the live socket (the agents' real events) makes it read again while a run goes. The Manager's retries are
 * drawn as a loop back to the Analysis Agent, a failed stage carries its reason, and the whole page stands still when
 * the system asks for reduced motion.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, openLive, type Assessment, type Workflow, type WorkflowStage } from './api';
import { Chip, type Link } from './connection';
import { icons } from './icons';
import { ago } from './riskParts';
import './agents.css';

const STATE_TEXT: Record<WorkflowStage['state'], string> = {
  done: 'Done', running: 'Working', waiting: 'Your turn', warn: 'Needs a look', failed: 'Failed', skipped: 'Not needed', pending: 'Not reached',
};
const OUTCOME: Record<Workflow['outcome'], string> = {
  none: 'Not analysed yet', running: 'Agents working', waiting_for_you: 'Waiting for a person', done: 'Finished', failed: 'Stopped at a stage',
};
const AGENT_ICON: Record<WorkflowStage['agent'], string> = {
  github: 'GH', analysis: 'AN', manager: 'MG', test: 'TA', report: 'RA', person: 'YOU', jira: 'JI',
};
const POLL_MS = 3000;

function Node({ s, index, active }: { s: WorkflowStage; index: number; active: boolean }) {
  return (
    <li className={`wf-node ${s.state} ag-${s.agent}${active ? ' current' : ''}`} style={{ ['--i' as string]: index }}
        aria-label={`${s.label}: ${STATE_TEXT[s.state]}${s.detail ? `. ${s.detail}` : ''}`}>
      <div className="wf-card">
        <span className="wf-badge" aria-hidden="true">{AGENT_ICON[s.agent]}</span>
        <b>{s.label}</b>
        <span className="wf-state">{STATE_TEXT[s.state]}</span>
        {s.detail && <span className="wf-detail">{s.detail}</span>}
        {!!s.retries && <span className="wf-retry" title="The Manager rejected an answer and asked again">↻ {s.retries} retr{s.retries === 1 ? 'y' : 'ies'}</span>}
        {s.keys && s.keys.length > 0 && <span className="wf-keys">{s.keys.join(' · ')}</span>}
      </div>
      <span className="wf-wire" aria-hidden="true"><i></i></span>
    </li>
  );
}

export default function AgentsView({ hidden, link, onGoConnect }: { hidden: boolean; link: Link | null; onGoConnect: () => void }) {
  const [prs, setPrs] = useState<Assessment[] | null>(null);
  const [pr, setPr] = useState<number | null>(null);
  const [flow, setFlow] = useState<Workflow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(false);
  const prRef = useRef<number | null>(null);
  prRef.current = pr;

  useEffect(() => {
    if (hidden || !link) return;
    api.riskFeed().then(f => {
      const seen = new Set<number>();
      const items = f.items.filter(a => !seen.has(a.pr_number) && seen.add(a.pr_number));
      setPrs(items);
      setPr(cur => cur ?? items[0]?.pr_number ?? null);
    }).catch(() => setPrs([]));
  }, [hidden, link]);

  const load = useCallback((n: number) => api.workflow(n).then(w => { if (prRef.current === n) { setFlow(w); setError(null); } })
    .catch(e => setError(e instanceof ApiError ? e.message : 'Could not read the workflow')), []);
  useEffect(() => { if (!hidden && pr !== null) { setFlow(null); load(pr); } }, [hidden, pr, load]);

  // the agents' real events: any step of this pull request makes the picture read again
  useEffect(() => {
    if (hidden || !link) return;
    let timer = 0;
    return openLive(event => {
      if (event.pr !== prRef.current || event.repo !== link.repo) return;
      clearTimeout(timer);
      timer = window.setTimeout(() => prRef.current !== null && load(prRef.current), 250);
    }, setLive);
  }, [hidden, link, load]);
  // the Test and Report agents work in the background: read again while anything is working
  useEffect(() => {
    if (hidden || pr === null || flow?.outcome !== 'running') return;
    const t = setInterval(() => load(pr), POLL_MS);
    return () => clearInterval(t);
  }, [hidden, pr, flow?.outcome, load]);

  const current = useMemo(() => flow?.stages.findIndex(s => s.state === 'running' || s.state === 'waiting' || s.state === 'failed') ?? -1, [flow]);
  const manager = flow?.stages.find(s => s.key === 'manager');

  if (!link) {
    return (
      <section hidden={hidden} className="lock-wrap">
        <article className="lock">
          <span className="lock-ico">{icons.integrations}</span>
          <h2>Connect a repository first</h2>
          <p>Agent Workflow follows each pull request of a connected repository through the agents and the three gates.</p>
          <div><button className="btn" onClick={onGoConnect}>Go to Integrations</button></div>
        </article>
      </section>
    );
  }

  return (
    <section hidden={hidden} className="workspace risk agents-view">
      <header className="rpage-head">
        <div>
          <h1>Agent Workflow</h1>
          <p className="lead">
            How a pull request of <b className="mono">{link.repo}</b> moves through the agents: the Analysis Agent scores it,
            the Manager checks every answer, the Test Agent runs and drafts tests, the Report Agent writes the ticket, and
            nothing moves past a gate without you. Drawn only from what was recorded.
          </p>
        </div>
        <div className="chips">
          <Chip on={live}>{live ? 'Live' : 'Connecting'}</Chip>
          {flow?.found && <Chip on={flow.outcome === 'done'}>{OUTCOME[flow.outcome]}</Chip>}
        </div>
      </header>

      <section className="rcard" aria-label="Pick a pull request">
        <div className="prs-head">
          <h2 className="rcard-title">Pull request</h2>
          <div className="prs-tools">
            {prs && prs.length > 0 && (
              <select className="rg-select" aria-label="Pull request to follow" value={pr ?? ''} onChange={e => setPr(Number(e.target.value))}>
                {prs.map(a => <option key={a.pr_number} value={a.pr_number}>#{a.pr_number} · {(a.title ?? '').slice(0, 60)}</option>)}
              </select>
            )}
          </div>
        </div>
        {!prs ? <div className="empty"><b>Loading</b>Reading the analysed pull requests.</div>
        : !prs.length ? <div className="empty"><b>No pull requests yet</b>The workflow appears once GitHub sends a pull request.</div>
        : error ? <div className="empty"><b>Could not read it</b>{error}</div>
        : !flow ? <div className="empty"><b>Loading</b>Reading PR #{pr}.</div>
        : !flow.found ? <div className="empty"><b>Not analysed</b>PR #{pr} has not reached the agents yet.</div>
        : (
          <div className={'wf-stage ' + flow.outcome}>
            <ol className="wf-track" aria-label={`Agent workflow of pull request ${flow.pr_number}`}>
              {flow.stages.map((s, i) => <Node key={s.key} s={s} index={i} active={i === current} />)}
            </ol>
            {!!manager?.retries && <div className="wf-loop" aria-hidden="true"><span>Manager → Analysis Agent: answer rejected, asked again</span></div>}
          </div>
        )}
      </section>

      {flow?.found && (
        <section className="rcard" aria-label="Recorded agent steps">
          <h2 className="rcard-title">What the agents recorded <span className="muted">· newest last</span></h2>
          {!flow.steps.length ? <div className="empty"><b>No saved steps</b>Steps are saved for analyses run since the agent log was added.</div> : (
            <ol className="live-steps wf-log">
              {flow.steps.map((s, i) => <li key={i} className={s.level}><span className="muted">{s.at ? ago(s.at) : ''}</span> {s.text}</li>)}
            </ol>
          )}
        </section>
      )}
    </section>
  );
}
