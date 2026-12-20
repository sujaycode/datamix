import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, setCsrfToken } from "../api/client";
import type { AuthSession } from "../api/types";

interface AuthContextValue {
  session: AuthSession | null;
  isLoading: boolean;
  applySession: (next: AuthSession | null) => void;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const applySession = useCallback((next: AuthSession | null) => {
    setCsrfToken(next?.csrf_token ?? null);
    setSession(next);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const current = await api.getMe();
      applySession(current);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        applySession(null);
      } else {
        applySession(null);
      }
    } finally {
      setIsLoading(false);
    }
  }, [applySession]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      applySession(null);
    }
  }, [applySession]);

  return (
    <AuthContext.Provider value={{ session, isLoading, applySession, refresh, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
