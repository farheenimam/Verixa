/* T-104 Jira Board: the team says whether it uses Kanban or Scrum, and sees every task of the Jira project in its real
 * statuses with what the last test run said about it. Every value comes from /api/jira; Jira stays the place where tasks
 * are written and assigned.
 */
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useCan } from './access';
import { ApiError, api, type JiraBoard, type JiraSettings, type JiraTask } from './api';
import type { Link } from './connection';
import { icons } from './icons';
import { ago } from './riskParts';
import { useToast } from './Toast';
import './team.css';
import './jira.css';

const POLL_MS = 60_000;
const PER_COLUMN = 30;
const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : 'Could not reach the server');
const VERDICT: Record<NonNullable<JiraTask['verdict']>, string> = {
  passed: 'Tests passed', failed: 'Tests failed', partial: 'Not proven yet', none: 'No related test',
};
const WAYS: [JiraSettings['methodology'], string, string][] = [
  ['kanban', 'Kanban', 'Work flows through the columns all the time. New bugs start in the first column.'],
  ['scrum', 'Scrum', 'Work is planned in sprints. New bugs join the active sprint and start in its first column.'],
];

function Settings({ board, onSaved }: { board: JiraBoard; onSaved: (b: JiraBoard) => void }) {
  const toast = useToast();
  const now = board.configured ? board : null;
  const [form, setForm] = useState<JiraSettings>({
    methodology: now?.methodology ?? 'kanban', auto_file: now?.auto_file ?? true, auto_done: now?.auto_done ?? true,
    initial_status: now?.initial_status, done_status: now?.done_status,
  });
  const [busy, setBusy] = useState(false);
  const set = (change: Partial<JiraSettings>) => setForm(f => ({ ...f, ...change }));
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try { onSaved(await api.setUpJira(form)); toast(now ? 'Jira settings saved' : `Connected to ${board.jira_name}`); }
    catch (err) { toast(messageOf(err)); setBusy(false); }
  }
  return (
    <form className="rcard jira-setup" onSubmit={save}>
      <h2 className="rcard-title">How does your team work in Jira?</h2>
      <div className="jira-ways" role="radiogroup" aria-label="Methodology">
        {WAYS.map(([id, name, text]) => (
          <label key={id} className={form.methodology === id ? 'on' : ''}>
            <input type="radio" name="methodology" checked={form.methodology === id} onChange={() => set({ methodology: id })} />
            <span><b>{name}</b><small>{text}</small></span>
          </label>
        ))}
      </div>
      <div className="jira-auto">
        <label><input type="checkbox" checked={form.auto_file} onChange={e => set({ auto_file: e.target.checked })} />
          <span><b>File bugs in Jira automatically</b>
            <small>Each real bug a test run finds is added to the board for the project manager to assign. Switch it off to approve every bug first.</small></span></label>
        <label><input type="checkbox" checked={form.auto_done} onChange={e => set({ auto_done: e.target.checked })} />
          <span><b>Move tasks to Done when their tests pass</b>
            <small>Only when every related test ran and passed. A task with a failing test is never moved.</small></span></label>
      </div>
      {now && (
        <div className="jira-pick">
          <label>New bugs start in
            <select className="rg-select" value={form.initial_status} onChange={e => set({ initial_status: e.target.value })}>
              {now.statuses.filter(s => s.category !== 'done').map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></label>
          <label>Finished tasks go to
            <select className="rg-select" value={form.done_status} onChange={e => set({ done_status: e.target.value })}>
              {now.statuses.filter(s => s.category === 'done').map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></label>
        </div>
      )}
      {now && (
        <div className="jira-mcp">
          <span><b>Move cards through Jira MCP</b>
            <small>{now.mcp ? "Connected. Atlassian's MCP server moves the cards on your Jira board."
              : "Optional. Sign in to Atlassian's MCP server and it moves the cards on your Jira board. Until then Verixa uses Jira's API."}</small></span>
          {now.mcp ? <button type="button" className="btn ghost sm" onClick={async () => {
            try { await api.disconnectMcp(); onSaved({ ...now, mcp: false }); toast('Jira MCP disconnected'); } catch (err) { toast(messageOf(err)); } }}>Disconnect</button>
            : <a className="btn ghost sm" href="/api/jira/mcp/connect">Connect Jira MCP</a>}
        </div>
      )}
      <button className="btn" disabled={busy}>{busy ? 'Reading Jira' : now ? 'Save settings' : `Connect ${board.jira_name}`}</button>
    </form>
  );
}

function Task({ t, manage, onSaved }: { t: JiraTask; manage: boolean; onSaved: (b: JiraBoard) => void }) {
  const toast = useToast();
  const [words, setWords] = useState(t.link ?? '');
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try { onSaved(await api.linkTask(t.id, words)); toast('Saved. The next test run uses these words'); }
    catch (err) { toast(messageOf(err)); }
    setBusy(false);
  }
  return (
    <details className="jira-card">
      <summary>
        <span className="jira-key">{t.key}<small>{t.kind}</small></span>
        <span className="jira-title">{t.summary}</span>
        <span className="jira-tags">
          {t.module && <small>{t.module}</small>}
          {t.verdict && t.verdict !== 'none' && <small className={'v-' + t.verdict}>{VERDICT[t.verdict]}</small>}
          {t.moved_at && <small>Moved by Verixa</small>}
        </span>
        <span className="jira-who">{t.assignee ?? 'Not assigned'}</span>
      </summary>
      <div className="jira-more">
        <p>{t.is_epic ? 'Holds other tasks, so test results never move it.' : t.note ? `${t.note} (${ago(t.checked_at)})` : 'No test run has checked this task yet.'}</p>
        {!t.is_epic && (t.bug_of ? <p>Verixa filed this bug. It is finished when the test that found it passes.</p>
          : <p>Matched to tests about: {t.words.length ? t.words.map(w => <code key={w}>{w}</code>) : 'nothing yet'}</p>)}
        {manage && !t.is_epic && !t.bug_of && (
          <form onSubmit={save}>
            <input value={words} onChange={e => setWords(e.target.value)} maxLength={200} disabled={busy}
                   placeholder="Other words, like: discount" aria-label={`Words that match ${t.key} to tests`} />
            <button className="btn ghost sm" disabled={busy || words.trim() === (t.link ?? '')}>Save</button>
          </form>
        )}
        <a href={t.url} target="_blank" rel="noopener noreferrer">Open {t.key} in Jira</a>
      </div>
    </details>
  );
}

export default function JiraView({ link, onGoConnect }: { link: Link | null; onGoConnect: () => void }) {
  const can = useCan();
  const [board, setBoard] = useState<JiraBoard | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [settings, setSettings] = useState(false);
  const [query, setQuery] = useState('');
  const [sprintOnly, setSprintOnly] = useState(true);
  const [full, setFull] = useState<string[]>([]);  // columns showing every task

  const load = useCallback((read: () => Promise<JiraBoard>) => read().then(b => { setBoard(b); setError(''); }).catch(e => setError(messageOf(e))), []);
  useEffect(() => {
    if (!link) return;
    load(api.jiraBoard);
    const timer = setInterval(() => { if (!document.hidden) load(api.jiraBoard); }, POLL_MS);
    return () => clearInterval(timer);
  }, [link, load]);

  if (!link) {
    return (
      <section className="lock-wrap"><article className="lock">
        <span className="lock-ico">{icons.board}</span>
        <h2>Connect a repository first</h2>
        <p>The Jira Board shows the tasks of the Jira project you connect.</p>
        <div><button className="btn" onClick={onGoConnect}>Go to Integrations</button></div>
      </article></section>
    );
  }

  const manage = can('manage_jira');
  const saved = (b: JiraBoard) => { setBoard(b); setSettings(false); setError(''); };
  const live = board?.configured ? board : null;
  const category = (t: JiraTask) => live?.statuses.find(s => s.id === t.status_id)?.category;
  const sprint = live?.methodology === 'scrum' ? live.tasks.find(t => t.sprint)?.sprint : undefined;
  const words = query.trim().toLowerCase();
  const tasks = (live?.tasks ?? []).filter(t => (!sprint || !sprintOnly || t.sprint)
    && (!words || `${t.key} ${t.summary} ${t.module ?? ''} ${t.assignee ?? ''}`.toLowerCase().includes(words)));
  const stats: [string, number, string][] = [
    ['To do', tasks.filter(t => category(t) === 'new').length, 'not started'],
    ['In progress', tasks.filter(t => category(t) === 'indeterminate').length, 'being worked on'],
    ['Done', tasks.filter(t => category(t) === 'done').length, 'finished'],
    ['Kept open', tasks.filter(t => t.verdict === 'failed' && category(t) !== 'done').length, 'a related test failed'],
  ];

  return (
    <section className="workspace risk jira">
      <header className="rpage-head">
        <div>
          <h1>Jira Board</h1>
          <p className="lead">{live
            ? <>Every task of <b>{link.project}</b> and what the last test run said about it.</>
            : <>Connect the board of <b>{link.project}</b>, so bugs and test results reach the people who plan the work.</>}</p>
        </div>
        {live && (
          <div className="team-actions jira-tools">
            <button className="btn ghost" disabled={busy} onClick={async () => { setBusy(true); await load(api.syncJira); setBusy(false); }}>{busy ? 'Refreshing' : 'Refresh'}</button>
            {manage && <button className="btn ghost" aria-expanded={settings} onClick={() => setSettings(!settings)}>Settings</button>}
          </div>
        )}
      </header>

      {error && <p className="team-note" role="alert">{error}</p>}
      {live?.error && <p className="team-note" role="status">Jira could not be read: {live.error}{live.synced_at ? `. Showing the tasks from ${ago(live.synced_at)}.` : ''}</p>}
      {!board && !error && <p className="lead" role="status">Reading the Jira board</p>}
      {board && !live && (manage ? <Settings board={board} onSaved={saved} />
        : <p className="team-note" role="status">The board is not connected yet. Somebody who may change the Jira settings can connect it here.</p>)}
      {live && settings && <Settings board={live} onSaved={saved} />}

      {live && (
        <>
          <div className="risk-stats">
            {stats.map(([label, value, sub]) => (
              <div className="risk-stat" key={label}><div className="risk-stat-label">{label}</div><div className="risk-stat-value">{value}</div><div className="risk-stat-sub">{sub}</div></div>
            ))}
          </div>
          <div className="jira-bar">
            <b>{live.methodology === 'scrum' ? sprint ? `Scrum: ${sprint}` : 'Scrum: no active sprint' : 'Kanban'}</b>
            <span className="jira-rule">{live.auto_file ? 'Bugs are filed automatically' : 'Every bug waits for approval'}. {live.auto_done ? 'Tasks move to Done when their tests pass' : 'Tasks are not moved automatically'}.</span>
            {sprint && <label><input type="checkbox" checked={sprintOnly} onChange={e => setSprintOnly(e.target.checked)} /> Active sprint only</label>}
            <input className="prs-search" type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search tasks" aria-label="Search tasks" />
          </div>
          <div className="jira-board" tabIndex={0} role="group" aria-label="Tasks by status">
            {live.statuses.map(s => {
              const here = tasks.filter(t => t.status_id === s.id), all = full.includes(s.id);
              return (
                <section key={s.id} className={'jira-col c-' + s.category} aria-label={s.name}>
                  <h2>{s.name}<small>{here.length}</small></h2>
                  {(all ? here : here.slice(0, PER_COLUMN)).map(t => <Task key={t.id} t={t} manage={manage} onSaved={setBoard} />)}
                  {!here.length && <p className="jira-none">No tasks</p>}
                  {!all && here.length > PER_COLUMN && <button className="btn ghost sm" onClick={() => setFull([...full, s.id])}>Show all {here.length}</button>}
                </section>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
