import { createContext, useContext } from 'react';
import type { Permission } from './api';
import type { View } from './Rail';

// T-103: hides what a member may not do. The server refuses it as well, so this is only for a clearer screen.
export const AccessContext = createContext<Permission[]>([]);
export function useCan() {
  const permissions = useContext(AccessContext);
  return (p: Permission) => permissions.includes(p);
}

export const VIEW_NEEDS: Partial<Record<View, Permission>> = {
  library: 'view_tests', risk: 'view_analysis', tests: 'view_tests', agents: 'view_analysis', jira: 'view_jira',
};
