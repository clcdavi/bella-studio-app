import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { api, ApiError, get, markAuthReady, post, setAuthToken, setUnauthorizedHandler } from './api';
import { registerForPush, unregisterPush } from './push';
import { getItem, setItem } from './storage';
import type { Role, User } from './types';

const TOKEN_KEY = 'bella.token';
const USER_KEY = 'bella.user';
const LOGOUT_WAIT_MS = 3000;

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
  /** Suma el panel de salón a una cuenta de clienta. */
  becomeOwner: () => Promise<void>;
  logout: () => Promise<void>;
  resetPassword: (email: string, code: string, password: string) => Promise<void>;
  deleteAccount: (password: string) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  // Hay sesión guardada, pero todavía no se pudo confirmar con el servidor.
  const unverified = useRef(false);
  // Cambia al cerrar sesión: descarta respuestas que lleguen tarde.
  const session = useRef(0);

  const clearSession = useCallback(async () => {
    session.current += 1;
    unverified.current = false;
    setAuthToken(null);
    setUser(null);
    await setItem(TOKEN_KEY, null);
    await setItem(USER_KEY, null);
  }, []);

  /** Trae el usuario de la sesión activa. Solo un 401 la cierra; sin conexión se conserva. */
  const verify = useCallback(async () => {
    const current = session.current;
    try {
      const me = await get<User>('/auth/me');
      if (session.current !== current) return;
      unverified.current = false;
      setUser(me);
      await setItem(USER_KEY, JSON.stringify(me));
      void registerForPush();
    } catch (e) {
      if (session.current !== current) return;
      if (e instanceof ApiError && e.status === 401) await clearSession();
      else unverified.current = true;
    }
  }, [clearSession]);

  const startSession = useCallback(
    async (token: string) => {
      setAuthToken(token);
      try {
        const me = await get<User>('/auth/me');
        await setItem(TOKEN_KEY, token);
        await setItem(USER_KEY, JSON.stringify(me));
        unverified.current = false;
        setUser(me);
      } catch (e) {
        await clearSession();
        throw e;
      }
      void registerForPush();
    },
    [clearSession],
  );

  const logout = useCallback(async () => {
    // Con límite de tiempo: sin conexión, cerrar sesión igual tiene que funcionar.
    await Promise.race([unregisterPush(), new Promise((r) => setTimeout(r, LOGOUT_WAIT_MS))]);
    await clearSession();
  }, [clearSession]);

  useEffect(() => {
    setUnauthorizedHandler(() => void clearSession());
    (async () => {
      try {
        const token = await getItem(TOKEN_KEY);
        setAuthToken(token);
        markAuthReady();
        if (!token) return;
        const saved = await getItem(USER_KEY);
        if (saved) {
          setUser(JSON.parse(saved) as User);
          setLoading(false); // abre enseguida; la verificación sigue de fondo
        }
        await verify();
      } catch {
        await clearSession().catch(() => undefined); // almacenamiento ilegible
      } finally {
        markAuthReady();
        setLoading(false);
      }
    })();
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active' && unverified.current) void verify();
    });
    return () => {
      sub.remove();
      setUnauthorizedHandler(null);
    };
  }, [clearSession, verify]);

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
        await startSession(access_token);
      },
      register: async (data) => {
        const { access_token } = await post<{ access_token: string }>('/auth/register', data);
        await startSession(access_token);
      },
      resetPassword: async (email, code, password) => {
        const { access_token } = await post<{ access_token: string }>('/auth/password/reset', {
          email,
          code,
          password,
        });
        await startSession(access_token);
      },
      becomeOwner: async () => {
        const me = await post<User>('/auth/me/owner');
        await setItem(USER_KEY, JSON.stringify(me));
        setUser(me);
      },
      deleteAccount: async (password) => {
        await api('DELETE', '/auth/me', { body: { password } });
        await clearSession();
      },
    }),
    [user, loading, logout, startSession, clearSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth fuera de AuthProvider');
  return ctx;
}
