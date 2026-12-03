/* Jira Sync (T-072, T-073, T-074): the bug tickets the Report and Ticket Agents wrote from real bugs, and gate 3.
 * Nothing is filed until a person presses Approve and file; every claim shows the evidence lines it cites.
 * Every value is read from /api/tickets; nothing is invented on this screen. */
import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, type TicketDraft } from './api';
import { icons } from './icons';
import { keep, peek } from './cache';
import type { Link } from './connection';
import { ago } from './riskParts';
import { useToast } from './Toast';
import './tickets.css';

const POLL_MS = 5000;
const STATE: Record<TicketDraft['state'], string> = {
  pending_approval: 'Waiting for approval', needs_human_review: 'Needs review', filed: 'Filed in Jira',
  filing_failed: 'Filing failed', rejected: 'Rejected' };
const SEVERITY: Record<TicketDraft['severity'], string> = { critical: 'high', high: 'high', medium: 'med', low: 'low' };
const OPEN_STATES: TicketDraft['state'][] = ['pending_approval', 'needs_human_review', 'filing_failed'];

interface Props { hidden: boolean; link: Link | null; onGoConnect: () => void }

function Ticket({ t, onChanged }: { t: TicketDraft; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const [busy, setBusy] = useState<'' | 'approve' | 'reject'>('');
  const [reason, setReason] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const decidable = OPEN_STATES.includes(t.state);

  async function approve() {
    setBusy('approve');
    try {
      const r = await api.approveTicket(t.id);
      toast(`Filed as ${r.jira_key}`);
      await onChanged();
    } catch (e) { toast((e instanceof ApiError ? e.message : 'Could not file the ticket').slice(0, 200)); await onChanged(); }
    finally { setBusy(''); }
  }
  async function reject() {
    if (!reason.trim()) { toast('Say why the ticket is rejected, for example "flaky test"'); return; }
    setBusy('reject');
    try { await api.rejectTicket(t.id, reason.trim()); setRejecting(false); await onChanged(); }
    catch (e) { toast((e instanceof ApiError ? e.message : 'Could not reject the ticket').slice(0, 200)); }
    finally { setBusy(''); }
  }

  const claims = t.root_cause.claims ?? [];
  return (
    <article className="rcard ticket" aria-label={t.summary}>
      <header className="ticket-head">
        <span className={'rbadge ' + SEVERITY[t.severity]}><i></i>{t.severity}</span>
        <h3>{t.summary}</h3>
        <span className={'ticket-state ' + t.state}>{STATE[t.state]}</span>
      </header>
      <p className="muted mono ticket-meta">
        {t.test_id} · run {t.run_id}{t.created_at ? ` · ${ago(t.created_at)}` : ''}
        {t.report_model ? ` · ${t.report_model}, ${t.report_attempts} attempt${t.report_attempts === 1 ? '' : 's'}` : ''}
        {t.root_cause.confidence ? ` · confidence ${t.root_cause.confidence}` : ''}
      </p>
      {t.root_cause.hypothesis && <p className="ticket-hyp"><b>Likely cause:</b> {t.root_cause.hypothesis}</p>}
      {claims.length > 0 && (
        <ul className="ticket-claims" aria-label="Claims and the evidence they cite">
          {claims.map((c, i) => (
            <li key={i}>{c.text} {c.cites.map(ref => <code key={ref} className="cite">{ref}</code>)}</li>
          ))}
        </ul>
      )}
      <details className="ticket-desc"><summary>Ticket text sent to Jira</summary><pre>{t.description}</pre></details>
      {t.errors.length > 0 && t.state !== 'filed' && (
        <p className="warnbox" role="note">{t.state === 'rejected' ? 'Rejected: ' : 'Why a person must check it: '}{t.errors.join('; ')}</p>
      )}
      <footer className="ticket-actions">
        {t.state === 'filed' && t.jira_url && (
          <a className="btn sm" href={t.jira_url} target="_blank" rel="noreferrer noopener">Open {t.jira_key} in Jira</a>
        )}
        {decidable && !rejecting && (
          <>
            <button className="btn sm" onClick={approve} disabled={!!busy}>{busy === 'approve' ? 'Filing…' : 'Approve and file'}</button>
            <button className="btn sm ghost" onClick={() => setRejecting(true)} disabled={!!busy}>Reject</button>
          </>
        )}
        {decidable && rejecting && (
          <>
            <input className="rg-input" aria-label="Why it is rejected" placeholder="Why, for example: flaky test" maxLength={500}
                   value={reason} onChange={e => setReason(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') reject(); }} />
            <button className="btn sm" onClick={reject} disabled={!!busy}>{busy === 'reject' ? 'Rejecting…' : 'Confirm reject'}</button>
            <button className="btn sm ghost" onClick={() => setRejecting(false)} disabled={!!busy}>Cancel</button>
          </>
        )}
      </footer>
    </article>
  );
}

export default function TicketsView({ hidden, link, onGoConnect }: Props) {
  const [items, setItems] = useState<TicketDraft[] | null>(() => peek<TicketDraft[]>('tickets') ?? null);
  const [failed, setFailed] = useState(false);
  const [filter, setFilter] = useState<'open' | 'all'>('open');

  const load = useCallback(() => api.tickets().then(r => { setItems(keep('tickets', r.items)); setFailed(false); })
    .catch(e => { if (!(e instanceof ApiError) || e.status !== 401) setFailed(true); }), []);
  useEffect(() => { if (!hidden && link) load(); }, [hidden, link, load]);
  useEffect(() => {  // a Run Now in progress can add drafts while this page is open
    if (hidden || !link) return;
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [hidden, link, load]);

  if (!link) {
    return (
      <section hidden={hidden} className="lock-wrap">
        <article className="lock">
          <span className="lock-ico">{icons.integrations}</span>
          <h2>Connect a repository first</h2>
          <p>Jira Sync files the bugs Verixa finds into the Jira project you connect, after you approve each one.</p>
          <div><button className="btn" onClick={onGoConnect}>Go to Integrations</button></div>
        </article>
      </section>
    );
  }

  const all = items ?? [];
  const shown = filter === 'open' ? all.filter(t => OPEN_STATES.includes(t.state)) : all;
  const count = (s: TicketDraft['state'][]) => all.filter(t => s.includes(t.state)).length;
  const tiles = [
    { label: 'Waiting for you', value: count(['pending_approval', 'needs_human_review', 'filing_failed']), cls: 'med', sub: 'approve or reject' },
    { label: 'Filed in Jira', value: count(['filed']), cls: 'low', sub: `in ${link.project}` },
    { label: 'Need review', value: count(['needs_human_review']), cls: 'high', sub: 'the agents were not sure' },
    { label: 'Rejected', value: count(['rejected']), cls: '', sub: 'never filed' },
  ];

  return (
    <section hidden={hidden} className="workspace risk">
      <header className="rpage-head">
        <div>
          <h1>Jira Sync</h1>
          <p className="lead">
            Each real bug from a test run of <b className="mono">{link.repo}</b> becomes a ticket draft: the Report Agent
            writes the likely cause, citing the log lines it rests on, and the Ticket Agent writes the ticket. Nothing
            reaches Jira until you approve it.
          </p>
        </div>
        <div className="chips">
          {failed && <span className="chip">Server not reachable</span>}
          <select className="rg-select" aria-label="Which tickets" value={filter} onChange={e => setFilter(e.target.value as 'open' | 'all')}>
            <option value="open">Waiting for a decision</option>
            <option value="all">All tickets</option>
          </select>
        </div>
      </header>
      <div className="rgrid rpanel">
        <div className="risk-stats">
          {tiles.map(t => (
            <div key={t.label} className={'risk-stat rcard ' + t.cls}>
              <div className="risk-stat-label">{t.label}</div>
              <div className="risk-stat-value">{t.value}</div>
              <div className="risk-stat-sub">{t.sub}</div>
            </div>
          ))}
        </div>
        {items === null ? (
          <p className="muted" role="status">Reading the ticket drafts…</p>
        ) : shown.length === 0 ? (
          <div className="rcard empty">
            <p>{all.length === 0
              ? 'No tickets yet. Press Run Now on an analysed pull request; each real bug the tests find gets a ticket draft here.'
              : 'Nothing is waiting for a decision. Choose "All tickets" to see filed and rejected ones.'}</p>
          </div>
        ) : (
          <div className="ticket-list">{shown.map(t => <Ticket key={t.id} t={t} onChanged={load} />)}</div>
        )}
      </div>
    </section>
  );
}
