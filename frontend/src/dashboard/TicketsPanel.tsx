/* Tickets (T-072) and gate 3 (T-074): the Report Agent's ticket draft for each real bug, with every claim and the log
 * line it cites, and the tester's decision. Nothing is filed in Jira until it is approved here; a filing Jira refused
 * keeps its approval and can be tried again. Every value comes from /api/tickets.
 */
import { useCallback, useEffect, useState } from 'react';
import { useCan } from './access';
import { ApiError, api, evidenceUrl, type TicketItem } from './api';
import { ago } from './riskParts';
import { useToast } from './Toast';

const SEVERITY = { high: 'high', medium: 'med', low: 'low' } as const;
const STATE = { draft: 'Waiting for you', approved: 'Approved, not filed', filed: 'Filed in Jira', rejected: 'Rejected' } as const;
const STATE_CLS = { draft: 'needs_human_review', approved: 'running', filed: 'scored', rejected: 'failed' } as const;
const BASIS = {
  agent_approved: 'Root cause checked by the Report Agent and both judges',
  needs_human_review: 'Root cause not confirmed by the agent’s checks: read it critically',
  evidence_only: 'Facts from the evidence only: no root cause hypothesis',
} as const;

function Ticket({ t, onChange }: { t: TicketItem; onChange: (t: TicketItem) => void }) {
  const toast = useToast();
  const can = useCan();
  const d = t.draft;
  const [title, setTitle] = useState(d.title);
  const [summary, setSummary] = useState(d.summary);
  const [why, setWhy] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const draft = t.state === 'draft';
  const cited = new Map(d.evidence.map(e => [e.ref, e.text]));

  async function act(run: () => Promise<TicketItem>, done: (r: TicketItem) => string) {
    setBusy(true);
    try { const r = await run(); onChange(r); toast(done(r)); }
    catch (e) { toast((e instanceof ApiError ? e.message : 'Something went wrong').slice(0, 240)); }
    finally { setBusy(false); }
  }
  const edits = {
    ...(title.trim() !== d.title ? { title: title.trim() } : {}), ...(summary.trim() !== d.summary ? { summary: summary.trim() } : {}),
  };
  const edited = Object.keys(edits).length > 0;
  const approve = () => act(() => api.approveTicket(t.id, edits), r => r.state === 'filed' ? `Filed as ${r.jira_key}` : 'Approved, but Jira did not take it: see the ticket');
  const reject = () => {
    if (!why.trim()) { toast('Say why it should not be filed'); return; }
    act(() => api.rejectTicket(t.id, why.trim()), () => 'Rejected: nothing was filed');
  };

  return (
    <tr><td className="rdetail" colSpan={5}><div className="rdetail-in ticket">
      <p className={'ticket-basis ' + t.basis}>{BASIS[t.basis]}{t.model ? ` · ${t.model}` : ''}</p>
      {d.review_notes.map(n => <p key={n} className="muted">{n}</p>)}
      {draft ? (
        <div className="ticket-edit">
          <label><span className="muted">Title</span>
            <input value={title} maxLength={120} onChange={e => setTitle(e.target.value)} disabled={busy || !can('edit_bugs')} /></label>
          <label><span className="muted">Summary</span>
            <textarea value={summary} maxLength={300} rows={2} onChange={e => setSummary(e.target.value)} disabled={busy || !can('edit_bugs')} /></label>
        </div>
      ) : <p><b>{d.title}</b><br /><span className="muted">{d.summary}</span></p>}

      <div className="ticket-cols">
        <section>
          <h3>Steps to reproduce</h3>
          <ol>{d.steps.map(s => <li key={s}>{s}</li>)}</ol>
          {(d.expected || d.actual) && <p><span className="muted">Expected</span> {d.expected ?? '—'}<br /><span className="muted">Actual</span> {d.actual ?? '—'}</p>}
          {d.hypothesis && <p><span className="muted">Root cause hypothesis ({d.confidence} confidence)</span><br />{d.hypothesis}</p>}
        </section>
        <section>
          <h3>What the evidence shows</h3>
          <ul className="ticket-claims">
            {d.claims.map(c => (
              <li key={c.text}>{c.text}
                {c.cites.map(r => <code key={r} title={cited.get(r) ?? ''} className="cite">{r}</code>)}</li>
            ))}
          </ul>
        </section>
      </div>
      <details className="ev-block">
        <summary>Cited log lines <span className="muted">secrets removed</span></summary>
        <pre className="ev-log">{d.evidence.map(e => `[${e.ref}] ${e.text}`).join('\n')}</pre>
      </details>
      {t.run_id && d.attachments.some(a => a.attach) && (
        <div className="rmeta">{d.attachments.filter(a => a.attach).map(a => (
          <a key={a.ref} href={evidenceUrl(t.run_id!, a.path)} target="_blank" rel="noopener noreferrer">
            <img className="ev-shot" src={evidenceUrl(t.run_id!, a.path)} alt={`Screenshot cited as ${a.ref}`} loading="lazy" />
          </a>))}</div>
      )}

      {t.note && <p className={'rstate-note ' + (t.state === 'rejected' ? 'warn' : 'error')}>{t.note}</p>}
      {draft ? (
        <div className="rmeta draft-acts">
          {edited && <button className="btn ghost sm" onClick={() => act(() => api.editTicket(t.id, edits), () => 'Changes saved')}
                             disabled={busy || !title.trim() || !summary.trim()}>Save changes</button>}
          {!can('manage_bugs') ? <span className="muted">Somebody who may manage bug reports decides whether it is filed in Jira.</span> : <>
          <button className="btn sm" onClick={approve} disabled={busy || !title.trim() || !summary.trim()}>{busy ? 'Filing…' : 'Approve and file in Jira'}</button>
          {rejecting ? (
            <span className="draft-reject">
              <input value={why} onChange={e => setWhy(e.target.value.slice(0, 1000))} placeholder="Why not file it?"
                     aria-label="Reason for rejecting the ticket" onKeyDown={e => { if (e.key === 'Enter' && !busy) reject(); }} autoFocus />
              <button className="btn ghost sm danger" onClick={reject} disabled={busy}>Reject</button>
              <button className="btn ghost sm" onClick={() => setRejecting(false)} disabled={busy}>Cancel</button>
            </span>
          ) : <button className="btn ghost sm danger" onClick={() => setRejecting(true)} disabled={busy}>Reject…</button>}
          </>}
        </div>
      ) : t.state === 'approved' && can('manage_bugs') ? (
        <div className="rmeta draft-acts">
          <button className="btn sm" onClick={() => act(() => api.fileTicket(t.id), r => r.state === 'filed' ? `Filed as ${r.jira_key}` : 'Jira still did not take it')}
                  disabled={busy}>{busy ? 'Filing…' : 'Try filing again'}</button>
        </div>
      ) : t.state === 'filed' ? (
        <p>Filed as {t.jira_url ? <a href={t.jira_url} target="_blank" rel="noopener noreferrer"><b>{t.jira_key}</b></a> : <b>{t.jira_key}</b>}
          {t.filed_at ? <span className="muted"> {ago(t.filed_at)}</span> : null}</p>
      ) : null}
    </div></td></tr>
  );
}

export default function TicketsPanel({ hidden }: { hidden: boolean }) {
  const toast = useToast();
  const [items, setItems] = useState<TicketItem[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const load = useCallback(() => api.tickets().then(r => setItems(r.items))
    .catch(e => { toast((e instanceof ApiError ? e.message : 'Could not read the tickets').slice(0, 200)); setItems([]); }), [toast]);
  useEffect(() => { if (!hidden) load(); }, [hidden, load]);
  const changed = (t: TicketItem) => setItems(cur => (cur ?? []).map(x => x.id === t.id ? t : x));
  const waiting = (items ?? []).filter(t => t.state === 'draft').length;

  return (
    <>
      <div className="prs-head">
        <h2 className="rcard-title">Tickets <span className="muted">· gate 3: nothing is filed in Jira without your approval</span></h2>
        <div className="prs-tools"><button className="btn ghost sm" onClick={load}>Refresh</button></div>
      </div>
      {!items ? <div className="empty"><b>Loading</b>Reading the ticket drafts.</div>
      : !items.length ? <div className="empty"><b>No tickets yet</b>A real bug found by Run Now gets a ticket draft here, written by the Report Agent.</div>
      : <>
        {waiting > 0 && <p className="muted draft-gaps">{waiting} ticket{waiting === 1 ? '' : 's'} wait{waiting === 1 ? 's' : ''} for your decision.</p>}
        <div className="tablewrap">
          <table className="grid risk-grid">
            <thead><tr><th>Ticket</th><th>Pull request</th><th>Severity</th><th>Evidence</th><th className="ract">Decision</th></tr></thead>
            {items.map(t => {
              const isOpen = open === t.id;
              return (
                <tbody key={t.id}>
                  <tr className={'risk-row' + (isOpen ? ' open' : '')} tabIndex={0} aria-expanded={isOpen}
                      onClick={() => setOpen(isOpen ? null : t.id)}
                      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(isOpen ? null : t.id); } }}>
                    <td><div className="rpr-title">{t.title}</div><div className="rpr-meta">{t.draft.test}</div></td>
                    <td className="muted">{t.pr_number ? `#${t.pr_number}` : '—'}</td>
                    <td><span className={'rbadge ' + SEVERITY[t.severity]}><i></i>{t.severity}</span></td>
                    <td className="muted">{t.draft.claims.length} cited fact{t.draft.claims.length === 1 ? '' : 's'}</td>
                    <td className="ract"><span className={'rstate ' + STATE_CLS[t.state]}>{t.state === 'filed' && t.jira_key ? t.jira_key : STATE[t.state]}</span></td>
                  </tr>
                  {isOpen && <Ticket t={t} onChange={changed} />}
                </tbody>
              );
            })}
          </table>
        </div>
      </>}
    </>
  );
}
