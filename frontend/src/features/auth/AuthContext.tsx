import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ApiError, apiRequest, getCsrfToken, setCsrfToken } from "../../services/apiClient";
import type { AuthMeResponse, CsrfResponse, UserSummary } from "../../types/api";

export type AuthStatus = "unknown" | "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: AuthStatus;
  user: UserSummary | null;
  linkedProviders: string[];
  ensureCsrf: (forceRefresh?: boolean) => Promise<string>;
  ensureSession: (forceRefresh?: boolean) => Promise<UserSummary | null>;
  applyAuthenticated: (me: AuthMeResponse) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("unknown");
  const [user, setUser] = useState<UserSummary | null>(null);
  const [linkedProviders, setLinkedProviders] = useState<string[]>([]);
  const inFlightSession = useRef<Promise<UserSummary | null> | null>(null);

  const ensureCsrf = useCallback(async (forceRefresh = false): Promise<string> => {
    const existing = getCsrfToken();
    if (existing && !forceRefresh) {
      return existing;
    }
    const res = await apiRequest<CsrfResponse>("/auth/csrf");
    setCsrfToken(res.csrf_token);
    return res.csrf_token;
  }, []);

  const ensureSession = useCallback(
    async (forceRefresh = false): Promise<UserSummary | null> => {
      if (!forceRefresh && (status === "authenticated" || status === "unauthenticated")) {
        return user;
      }
      if (inFlightSession.current) {
        return inFlightSession.current;
      }
      setStatus("loading");
      const task = (async () => {
        try {
          const me = await apiRequest<AuthMeResponse>("/auth/me");
          setUser(me.user);
          setLinkedProviders(me.linked_providers);
          setStatus("authenticated");
          await ensureCsrf(false);
          return me.user;
        } catch (err) {
          if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
            setUser(null);
            setLinkedProviders([]);
            setStatus("unauthenticated");
            return null;
          }
          setUser(null);
          setLinkedProviders([]);
          setStatus("unauthenticated");
          return null;
        } finally {
          inFlightSession.current = null;
        }
      })();
      inFlightSession.current = task;
      return task;
    },
    [ensureCsrf, status, user]
  );

  const applyAuthenticated = useCallback(
    async (me: AuthMeResponse) => {
      setUser(me.user);
      setLinkedProviders(me.linked_providers);
      setStatus("authenticated");
      // Fetch fresh session-bound CSRF token after login/rotation.
      await ensureCsrf(true);
    },
    [ensureCsrf]
  );

  const logout = useCallback(async () => {
    try {
      const token = await ensureCsrf(false);
      await apiRequest<void>("/auth/logout", { method: "POST", csrfToken: token });
    } finally {
      setCsrfToken(null);
      setUser(null);
      setLinkedProviders([]);
      setStatus("unauthenticated");
    }
  }, [ensureCsrf]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      linkedProviders,
      ensureCsrf,
      ensureSession,
      applyAuthenticated,
      logout,
    }),
    [status, user, linkedProviders, ensureCsrf, ensureSession, applyAuthenticated, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
