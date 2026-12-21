import type { ReactNode } from 'react';
import AccountMenu from './AccountMenu';
import { VIEW_NEEDS, useCan } from './access';
import type { Account } from './api';
import { icons } from './icons';

export type View = 'connect' | 'library' | 'security' | 'risk' | 'tests' | 'agents' | 'jira' | 'team' | 'profile';

interface Props {
  view: View;
  onView: (view: View) => void;
  account: Account | null;
  unsavedChanges: number;
  onSignedOut: () => void;
}


// The narrow navigation bar on the left
export default function Rail({ view, onView, account, unsavedChanges, onSignedOut }: Props) {
  const can = useCan();
  const item = (target: View, label: string, icon: ReactNode) => (!VIEW_NEEDS[target] || can(VIEW_NEEDS[target]!)) && (
    <button className={'ri' + (view === target ? ' active' : '')} aria-label={label} data-tip={label} onClick={() => onView(target)}>
      {icon}
    </button>
  );

  return (
    <aside className="rail">
      <a className="logo" href="/" aria-label="Back to the Verixa website" data-tip="Back to website">
        <img src="/assets/verixa-logo.webp" width="192" height="192" alt="Verixa" />
      </a>
      <nav className="rail-nav" aria-label="Main">
        {item('risk', 'Risk Analysis', icons.pullRequests)}
        {item('tests', 'Test Runs', icons.testRuns)}
        <span className="sep"></span>
        {item('library', 'Test Library', icons.library)}
        {item('agents', 'Agent Workflow', icons.agentLogs)}
        {item('jira', 'Jira Board', icons.board)}
        {item('team', 'Team', icons.team)}
        {item('connect', 'Integrations', icons.integrations)}
      </nav>
      <AccountMenu account={account} unsavedChanges={unsavedChanges} onIntegrations={() => onView('connect')}
                   onSecurity={() => onView('security')} onProfile={() => onView('profile')} onSignedOut={onSignedOut} />
    </aside>
  );
}
