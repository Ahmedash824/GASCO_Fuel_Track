import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import { onSessionChange, refreshSession, setAccessToken } from '../api/client';
import * as endpoints from '../api/endpoints';
import type { Me, Permission, TokenResponse } from '../api/types';

type AuthState =
  | { status: 'loading'; user: null }
  | { status: 'anonymous'; user: null }
  | { status: 'authenticated'; user: Me };

interface AuthApi {
  state: AuthState;
  login: (employeeNo: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  changePassword: (current: string, next: string) => Promise<void>;
  can: (permission: Permission) => boolean;
}

const AuthContext = createContext<AuthApi | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading', user: null });

  const setUser = useCallback((user: Me | null) => {
    setState(user ? { status: 'authenticated', user } : { status: 'anonymous', user: null });
  }, []);

  const accept = useCallback(
    (tokens: TokenResponse) => {
      setAccessToken(tokens.access_token);
      setUser(tokens.user);
      return tokens.user;
    },
    [setUser],
  );

  // Restore the session from the refresh cookie on page load.
  useEffect(() => {
    onSessionChange(setUser);
    void refreshSession();
    return () => onSessionChange(null);
  }, [setUser]);

  const api = useMemo<AuthApi>(
    () => ({
      state,
      login: async (employeeNo, password) => accept(await endpoints.login(employeeNo, password)),
      logout: async () => {
        try {
          await endpoints.logout();
        } finally {
          setAccessToken(null);
          setUser(null);
        }
      },
      changePassword: async (current, next) => {
        accept(await endpoints.changePassword(current, next));
      },
      can: (permission) =>
        state.status === 'authenticated' && state.user.permissions.includes(permission),
    }),
    [state, accept, setUser],
  );

  return <AuthContext.Provider value={api}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthApi {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

/** The signed-in user. Only call below a route guard that guarantees authentication. */
export function useMe(): Me {
  const { state } = useAuth();
  if (state.status !== 'authenticated') throw new Error('not authenticated');
  return state.user;
}
