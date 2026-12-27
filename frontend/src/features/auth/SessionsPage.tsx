import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { CursorPage, RevokeAllResponse, SessionSummary } from "../../types/api";
import { useAuth } from "./AuthContext";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

export function SessionsPage() {
  const navigate = useNavigate();
  const { linkedProviders, ensureCsrf, logout } = useAuth();
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadSessions = useCallback(async () => {
    setErrorMessage(null);
    try {
      const page = await apiRequest<CursorPage<SessionSummary>>("/auth/sessions?limit=50");
      setSessions(page.items);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Failed to load active sessions.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const page = await apiRequest<CursorPage<SessionSummary>>("/auth/sessions?limit=50");
        if (active) setSessions(page.items);
      } catch (err) {
        if (active) {
          setErrorMessage(
            err instanceof ApiError ? err.message : "Failed to load active sessions."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  async function handleRevokeOne(session: SessionSummary) {
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      await apiRequest<void>(`/auth/sessions/${session.session_handle_id}`, {
        method: "DELETE",
        csrfToken: csrf,
      });
      if (session.is_current) {
        await logout();
        navigate("/login", { replace: true });
        return;
      }
      setStatusMessage("Session revoked.");
      await loadSessions();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not revoke session.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRevokeAll(keepCurrent: boolean) {
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const res = await apiRequest<RevokeAllResponse>("/auth/sessions/revoke-all", {
        method: "POST",
        csrfToken: csrf,
        body: { keep_current: keepCurrent },
      });
      if (!keepCurrent) {
        await logout();
        navigate("/login", { replace: true });
        return;
      }
      setStatusMessage(`Revoked ${res.revoked_count} other session(s).`);
      await loadSessions();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not revoke sessions.");
    } finally {
      setBusy(false);
    }
  }

  const hasGoogle = linkedProviders.includes("google_oidc");

  return (
    <section className="mx-auto max-w-3xl space-y-6">
      <div className="paper-card rounded-2xl p-8">
        <h1 className="text-3xl font-medium text-ink">Active sessions</h1>
        <p className="mt-2 text-sm text-ink-muted">
          Each entry displays a non-secret public session handle. Session tokens remain strictly
          inside HttpOnly server-validated cookies.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-5 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
          >
            {errorMessage}
          </div>
        ) : null}

        {statusMessage ? (
          <div
            role="status"
            className="mt-5 rounded-lg border border-pine-border bg-pine-soft px-4 py-3 text-sm text-pine"
          >
            {statusMessage}
          </div>
        ) : null}

        <div className="mt-5 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleRevokeAll(true)}
            className="rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-linen disabled:opacity-50"
          >
            Revoke other sessions
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleRevokeAll(false)}
            className="rounded-lg bg-crimson px-4 py-2 text-sm font-medium text-white transition-colors hover:opacity-90 disabled:opacity-50"
          >
            Sign out everywhere
          </button>
        </div>

        {loading ? (
          <p className="mt-6 text-sm text-ink-muted">Loading sessions…</p>
        ) : (
          <ul className="mt-6 divide-y divide-paper-border">
            {sessions.map((sess) => (
              <li
                key={sess.session_handle_id}
                className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-ink">
                      {sess.session_handle_id}
                    </span>
                    {sess.is_current ? (
                      <span className="rounded-full border border-pine-border bg-pine-soft px-2.5 py-0.5 text-xs font-medium text-pine">
                        Current
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-ink-muted">
                    {sess.user_agent_summary ?? "Unknown device"} · Last seen{" "}
                    {new Date(sess.last_seen_at).toLocaleString()}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleRevokeOne(sess)}
                  className="self-start rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-paper-linen disabled:opacity-50 sm:self-center"
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="paper-card rounded-2xl p-6 sm:p-8">
        <h2 className="text-xl font-medium text-ink">Linked sign-in providers</h2>
        <p className="mt-1.5 text-sm text-ink-muted">
          Connected: {linkedProviders.length > 0 ? linkedProviders.join(", ") : "None"}
        </p>
        {!hasGoogle ? (
          <a
            href={`${API_BASE}/auth/google/start?intent=link`}
            className="mt-4 inline-block rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-linen"
          >
            Link Google account
          </a>
        ) : null}
      </div>
    </section>
  );
}
