/* T-103: invitations waiting for this account, and which project is open when it is in more than one. Nothing is shown
 * to somebody who only has their own. Another project means other data everywhere, so the page starts again. */
import { useEffect, useState } from 'react';
import { ApiError, api, type Workspace } from './api';
import { clearCache } from './cache';
import { useToast } from './Toast';
import './team.css';

export const ROLE_NAME: Record<Workspace['role'], string> = {
  admin: 'Admin', developer: 'Developer', tester: 'Tester', project_manager: 'Project manager', viewer: 'Viewer',
};

export default function WorkspaceBar() {
  const toast = useToast();
  const [items, setItems] = useState<Workspace[]>([]);
  const [busy, setBusy] = useState(false);
  const load = () => api.workspaces().then(r => setItems(r.items)).catch(() => {});  // the page works without the bar
  useEffect(() => { load(); }, []);

  async function act(run: () => Promise<unknown>, restart: boolean) {
    setBusy(true);
    try {
      await run();
      if (restart) { clearCache(); location.reload(); return; }
      await load();
    } catch (e) { toast(e instanceof ApiError ? e.message : 'Something went wrong'); }
    setBusy(false);
  }

  const invited = items.filter(w => !w.joined), joined = items.filter(w => w.joined);
  if (!invited.length && joined.length < 2) return null;
  const open = joined.find(w => w.open);
  return (
    <div className="wsbar">
      {invited.map(w => (
        <div className="wsbar-row" key={w.member_id} role="status">
          <span><b>{w.admin}</b> invited you to <b className="mono">{w.repo}</b> with the role {ROLE_NAME[w.role]}.</span>
          <span className="wsbar-acts">
            <button className="btn sm" disabled={busy} onClick={() => act(() => api.joinWorkspace(w.member_id!), true)}>Join project</button>
            <button className="btn ghost sm" disabled={busy} onClick={() => act(() => api.leaveWorkspace(w.member_id!), false)}>Decline</button>
          </span>
        </div>
      ))}
      {joined.length > 1 && (
        <div className="wsbar-row">
          <label>Project{' '}
            <select className="rg-select" value={open?.member_id ?? ''} disabled={busy}
                    onChange={e => { const id = Number(e.target.value) || null; act(() => api.openWorkspace(id), true); }}>
              {joined.map(w => <option key={w.member_id ?? 0} value={w.member_id ?? ''}>
                {w.admin ? `${w.repo} (${w.admin})` : w.repo ?? 'My own project (not connected)'}</option>)}
            </select>
          </label>
          {open?.admin && <span className="access-none">Your role here: {ROLE_NAME[open.role]}</span>}
        </div>
      )}
    </div>
  );
}
