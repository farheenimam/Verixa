/* T-103: who may use this project in Verixa and what each of them may do. Only the admin gets the controls; the server
 * refuses anybody else. Every change counts from that person's next click. */
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, api, type Access, type Member, type Permission, type Role } from './api';
import { icons } from './icons';
import { initials } from './riskParts';
import { useToast } from './Toast';
import { ROLE_NAME } from './WorkspaceBar';

const ROLES: Role[] = ['developer', 'tester', 'project_manager', 'viewer'];
const AREAS: [string, Permission[]][] = [
  ['Analysis', ['view_analysis', 'run_analysis']], ['Testing', ['view_tests', 'run_tests', 'manage_tests']],
  ['Bug reports', ['view_bugs', 'create_bugs', 'edit_bugs', 'manage_bugs']], ['Jira', ['view_jira', 'manage_jira']],
];

// The set after one switch: turning on brings what it needs, turning off takes away what needs it
function toggled(access: Access, m: Member, p: Permission): Permission[] {
  const set = new Set(m.permissions);
  if (!set.has(p)) {
    for (let next: Permission | undefined = p; next; next = access.needs[next]) set.add(next);
  } else {
    const drop = (q: Permission) => {
      set.delete(q);
      (Object.keys(access.needs) as Permission[]).filter(k => access.needs[k] === q && set.has(k)).forEach(drop);
    };
    drop(p);
  }
  return [...set];
}

export default function AccessCard() {
  const toast = useToast();
  const [access, setAccess] = useState<Access | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  const [removing, setRemoving] = useState<number | null>(null);
  const [who, setWho] = useState('');
  const [role, setRole] = useState<Role>('developer');
  const [busy, setBusy] = useState(false);
  const load = () => api.members().then(a => { setAccess(a); setError(''); })
    .catch(e => setError(e instanceof ApiError ? e.message : 'Could not read the members'));
  useEffect(() => { load(); }, []);

  async function act(run: () => Promise<unknown>, done: string) {
    setBusy(true);
    try { await run(); toast(done); await load(); return true; }
    catch (e) { toast(e instanceof ApiError ? e.message : 'Something went wrong'); return false; }
    finally { setBusy(false); }
  }
  async function add(e: FormEvent) {
    e.preventDefault();
    if (!who.trim()) return;
    if (await act(() => api.addMember(who.trim(), role), `Added. ${who.trim()} sees the invitation after signing in to Verixa`)) setWho('');
  }

  return (
    <div className="rcard rtable access">
      <h2 className="rcard-title">Access in Verixa</h2>
      <p className="access-lead">
        {!access ? 'Reading who has access.' : access.can_manage
          ? 'You are the admin and can do everything. Members work in this project through your GitHub and Jira links, only as far as you allow.'
          : `${access.admin} is the admin of this project and decides what each member may do.`}
      </p>
      {error && <p className="team-note" role="alert">{error}</p>}
      {access?.can_manage && (
        <form className="access-add" onSubmit={add}>
          <input className="prs-search" value={who} onChange={e => setWho(e.target.value)} maxLength={254}
                 placeholder="Email or GitHub username" aria-label="Email or GitHub username" disabled={busy} />
          <select className="rg-select" aria-label="Role of the new member" value={role} onChange={e => setRole(e.target.value as Role)} disabled={busy}>
            {ROLES.map(r => <option key={r} value={r}>{ROLE_NAME[r]}</option>)}
          </select>
          <button className="btn sm" disabled={busy || !who.trim()}>Add member</button>
        </form>
      )}
      <ul className="access-list">
        {access?.members.map(m => {
          const shown = open === m.id, own = access.roles[m.role];
          const custom = own.length !== m.permissions.length || own.some(p => !m.permissions.includes(p));
          return (
            <li key={m.id}>
              <div className="access-row">
                <span className="team-face" aria-hidden="true">{m.joined ? initials(m.name) : icons.user}</span>
                <span className="access-name"><b>{m.name}</b>{m.is_you && <small>You</small>}{!m.joined && <small>Invited</small>}{custom && <small>Custom permissions</small>}
                  {m.who && m.who !== m.name && <i>{m.who}</i>}</span>
                {access.can_manage ? (
                  <select className="rg-select" aria-label={`Role of ${m.name}`} value={m.role} disabled={busy}
                          onChange={e => { const r = e.target.value as Role; act(() => api.changeMember(m.id, r), `${m.name} now has the role ${ROLE_NAME[r]}`); }}>
                    {ROLES.map(r => <option key={r} value={r}>{ROLE_NAME[r]}</option>)}
                  </select>
                ) : <span className="team-role">{ROLE_NAME[m.role]}</span>}
                <button className="btn ghost sm" aria-expanded={shown} aria-label={`Permissions of ${m.name}`} onClick={() => setOpen(shown ? null : m.id)}>Permissions</button>
                {access.can_manage && (removing === m.id ? <>
                  <button className="btn ghost sm danger" disabled={busy}
                          onClick={() => act(() => api.removeMember(m.id), `${m.name} no longer has access`).then(() => setRemoving(null))}>Yes, remove</button>
                  <button className="btn ghost sm" onClick={() => setRemoving(null)}>Keep</button>
                </> : <button className="btn ghost sm" aria-label={`Remove ${m.name}`} onClick={() => setRemoving(m.id)}>Remove</button>)}
              </div>
              {shown && (
                <div className="access-perms">
                  {AREAS.map(([area, list]) => (
                    <fieldset key={area} disabled={busy || !access.can_manage}>
                      <legend>{area}</legend>
                      {list.map(p => (
                        <label key={p}><input type="checkbox" checked={m.permissions.includes(p)}
                          onChange={() => act(() => api.changeMember(m.id, m.role, toggled(access, m, p)), 'Permissions saved')} />
                          {access.permissions[p][0].toUpperCase() + access.permissions[p].slice(1)}</label>
                      ))}
                    </fieldset>
                  ))}
                </div>
              )}
            </li>
          );
        })}
        {access && !access.members.length && <li className="access-none">Nobody else has access yet.</li>}
      </ul>
    </div>
  );
}
