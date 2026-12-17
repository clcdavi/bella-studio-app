import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { get, post, setAuthToken, setUnauthorizedHandler } from './api';
import { registerForPush } from './push';
import { getItem, setItem } from './storage';
import type { Role, User } from './types';

const TOKEN_KEY = 'bella.token';

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (data: {
    email: string;
    password: string;
    full_name: string;
    phone?: string;
    role: Role;
  }) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const applyToken = useCallback(async (token: string | null) => {
    setAuthToken(token);
    await setItem(TOKEN_KEY, token);
    setUser(token ? await get<User>('/auth/me') : null);
    if (token) void registerForPush();
  }, []);

  const logout = useCallback(() => applyToken(null), [applyToken]);

  useEffect(() => {
    setUnauthorizedHandler(() => void logout());
    (async () => {
      try {
        const token = await getItem(TOKEN_KEY);
        if (token) await applyToken(token);
      } catch {
        await applyToken(null).catch(() => undefined);
      } finally {
        setLoading(false);
      }
    })();
    return () => setUnauthorizedHandler(null);
  }, [applyToken, logout]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      logout,
      login: async (email, password) => {
        const { access_token } = await post<{ access_token: string }>('/auth/login', {
          email,
          password,
        });
        await applyToken(access_token);
      },
      register: async (data) => {
        const { access_token } = await post<{ access_token: string }>('/auth/register', data);
        await applyToken(access_token);
      },
    }),
    [user, loading, logout, applyToken],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth fuera de AuthProvider');
  return ctx;
}
