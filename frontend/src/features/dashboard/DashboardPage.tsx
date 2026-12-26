import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { DashboardResponse } from "../../types/api";
import { useAuth } from "../auth/AuthContext";

export function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await apiRequest<DashboardResponse>("/dashboard");
        if (active) setData(res);
      } catch (err) {
        if (!active) return;
        setErrorMessage(
          err instanceof ApiError ? err.message : "Could not load dashboard summary."
        );
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <section className="space-y-6">
      {user && !user.email_verified ? (
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
        >
          Your email address is not yet verified. Complete email verification to unlock all
          learning features.
        </div>
      ) : null}

      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-2xl font-bold text-slate-900">
          Welcome{user ? `, ${user.display_name}` : ""}
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Manage your learning profile and active sessions. Lesson generation and document upload
          arrive in Phases 4 and 5.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {errorMessage}
          </div>
        ) : null}

        <div className="mt-6 grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
              Total lessons
            </p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {data?.stats.lessons_total ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
              Documents uploaded
            </p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {data?.stats.documents_total ?? 0}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
              Pending reviews
            </p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {data?.stats.pending_recommendations ?? 0}
            </p>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            to="/profile"
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Edit preferences
          </Link>
          <Link
            to="/sessions"
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-900 hover:bg-slate-50"
          >
            Manage sessions
          </Link>
        </div>
      </div>
    </section>
  );
}
