/* T-101 Team: everybody on this project's GitHub repository and Jira project in one list, with their roles in both.
 * The server reads GitHub and Jira again when its copy is older than two minutes, so asking every minute while the page
 * is open is enough for a person added or removed there to appear or go here.
 */
import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, type Team } from './api';
import type { Link } from './connection';
import AccessCard from './AccessCard';
import { useCan } from './access';
import { icons } from './icons';
import { ago } from './riskParts';
import { useToast } from './Toast';
import './team.css';

const POLL_MS = 60_000;
const messageOf = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
const initials = (name: string) => name.split(/[\s.\-_]+/).filter(Boolean).map(w => [...w][0]).slice(0, 2).join('').toUpperCase();

export default function TeamView({ link, onGoConnect }: { link: Link | null; onGoConnect: () => void }) {
  const toast = useToast();
  const can = useCan();
  const [team, setTeam] = useState<Team | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'refresh' | 'send' | null>(null);

  const load = useCallback((read: () => Promise<Team>) => read().then(t => { setTeam(t); setError(null); })
    .catch(e => setError(messageOf(e, 'Could not read the team'))), []);
  useEffect(() => {
    if (!link) return;
    load(api.team);
    const timer = setInterval(() => { if (!document.hidden) load(api.team); }, POLL_MS);
    return () => clearInterval(timer);
  }, [link, load]);

  async function refresh() {
    setBusy('refresh');
    await load(api.refreshTeam);
    setBusy(null);
  }
  async function send() {
    setBusy('send');
    try {
      const sent = await api.sendShipCheck();
      toast(`Sent to Jira: ${sent.prs} pull request${sent.prs === 1 ? '' : 's'} and ${sent.members} team member${sent.members === 1 ? '' : 's'}`);
    } catch (e) {
      toast(messageOf(e, 'Could not send to Jira'));
    }
    setBusy(null);
  }

  if (!link) {
    return (
      <section className="lock-wrap">
        <article className="lock">
          <span className="lock-ico">{icons.team}</span>
          <h2>Connect a repository first</h2>
          <p>Team brings together everybody on the GitHub repository and the Jira project you connect.</p>
          <div><button className="btn" onClick={onGoConnect}>Go to Integrations</button></div>
        </article>
      </section>
    );
  }

  const people = team?.members.filter(m => !m.is_group) ?? [];
  const stats: [string, number, string][] = [
    ['People', people.length, 'on this project'],
    ['On both', people.filter(m => m.github && m.jira).length, 'GitHub and Jira'],
    ['GitHub only', people.filter(m => !m.jira).length, 'not listed in Jira by name'],
    ['Jira only', people.filter(m => !m.github).length, 'no access to the code'],
  ];

  return (
    <section className="workspace risk team-view">
      <header className="rpage-head">
        <div>
          <h1>Team</h1>
          <p className="lead">
            Everybody on <b className="mono">{link.repo}</b> and in the Jira project <b>{link.project}</b>, as one team.
            People added, changed or removed there are updated here.
          </p>
        </div>
        <div className="team-actions">
          <button className="btn ghost" onClick={refresh} disabled={busy !== null}>{busy === 'refresh' ? 'Refreshing' : 'Refresh'}</button>
          {can('manage_jira') && <button className="btn" onClick={send} disabled={busy !== null || !team}
                  title="Everybody who can open the Jira project can read what is sent: pull request titles, risk, test counts, and names with roles">
            {busy === 'send' ? 'Sending' : 'Send ship check to Jira'}
          </button>}
        </div>
      </header>

      <AccessCard />
      {error && <p className="team-note" role="alert">{error}</p>}
      {team && (['github', 'jira'] as const).map(s => team.sources[s].error && (
        <p className="team-note" role="status" key={s}>
          {s === 'github' ? 'GitHub' : 'Jira'} could not be read: {team.sources[s].error}
          {team.sources[s].synced_at ? `. Showing the list from ${ago(team.sources[s].synced_at!)}.` : ''}
        </p>
      ))}
      {!team && !error && <p className="lead" role="status">Reading the team from GitHub and Jira</p>}

      {team && (
        <>
          <div className="risk-stats">
            {stats.map(([label, value, sub]) => (
              <div className="risk-stat" key={label}>
                <div className="risk-stat-label">{label}</div>
                <div className="risk-stat-value">{value}</div>
                <div className="risk-stat-sub">{sub}</div>
              </div>
            ))}
          </div>
          <div className="rcard rtable">
            <h2 className="rcard-title">On GitHub and Jira</h2>
            <div className="team-scroll">
              <table className="team-table">
                <thead><tr><th scope="col">Member</th><th scope="col">GitHub</th><th scope="col">Jira</th><th scope="col">Open pull requests</th></tr></thead>
                <tbody>
                  {team.members.map(m => (
                    <tr key={`${m.github?.login ?? ''}|${m.name}|${m.jira?.role ?? ''}`}>
                      <th scope="row"><div className="team-who">
                        <span className="team-face" aria-hidden="true">{m.is_group ? icons.team : initials(m.name)}</span>
                        <span className="team-name">
                          {m.name}{m.is_you && <small>You</small>}{m.is_group && <small>Jira group</small>}
                          {m.matched_by === 'name' && <small title="The GitHub and Jira accounts have the same full name">Matched by name</small>}
                        </span>
                      </div></th>
                      <td>{m.github ? <><span className="team-role">{m.github.role}</span> <span className="mono">{m.github.login}</span></> : <span className="team-none">Not on the repository</span>}</td>
                      <td>{m.jira ? m.jira.role.split(', ').map(r => <span className="team-role" key={r}>{r}</span>) : <span className="team-none">Not listed in Jira</span>}</td>
                      <td>{m.github ? m.open_prs : <span className="team-none">None</span>}</td>
                    </tr>
                  ))}
                  {!team.members.length && <tr><td colSpan={4} className="team-none">Nobody was found yet.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
