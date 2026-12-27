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
    <section className="space-y-8">
      {user && !user.email_verified ? (
        <div
          role="alert"
          className="rounded-xl border border-terracotta-border bg-terracotta-soft p-4 text-sm text-terracotta"
        >
          Your email address is not yet verified. Complete email verification to unlock all
          learning features.
        </div>
      ) : null}

      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-paper-border pb-6">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-ink-muted">Overview</p>
          <h1 className="mt-1 text-3xl font-medium text-ink sm:text-4xl">
            Welcome{user ? `, ${user.display_name}` : ""}
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-ink-muted">
            Track your study library, generate tailored lessons, and review pending adaptation
            recommendations.
          </p>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <Link
            to="/documents"
            className="rounded-lg bg-pine px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-pine-hover"
          >
            + Upload Document
          </Link>
          <Link
            to="/lessons"
            className="rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-linen"
          >
            Generate Lesson
          </Link>
        </div>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
        >
          {errorMessage}
        </div>
      ) : null}

      <div className="grid gap-5 sm:grid-cols-3">
        <div className="paper-card rounded-2xl p-6">
          <p className="text-xs font-medium uppercase tracking-wider text-ink-muted">
            Total lessons
          </p>
          <p className="font-editorial mt-2 text-4xl font-medium text-ink">
            {data?.stats.lessons_total ?? 0}
          </p>
          <Link
            to="/lessons"
            className="mt-3 inline-block text-xs font-medium text-pine hover:underline"
          >
            Open lessons →
          </Link>
        </div>

        <div className="paper-card rounded-2xl p-6">
          <p className="text-xs font-medium uppercase tracking-wider text-ink-muted">
            Documents uploaded
          </p>
          <p className="font-editorial mt-2 text-4xl font-medium text-ink">
            {data?.stats.documents_total ?? 0}
          </p>
          <Link
            to="/documents"
            className="mt-3 inline-block text-xs font-medium text-pine hover:underline"
          >
            Manage documents →
          </Link>
        </div>

        <div className="paper-card rounded-2xl p-6">
          <p className="text-xs font-medium uppercase tracking-wider text-ink-muted">
            Pending reviews
          </p>
          <p className="font-editorial mt-2 text-4xl font-medium text-ink">
            {data?.stats.pending_recommendations ?? 0}
          </p>
          <p className="mt-3 text-xs text-ink-muted">Feedback recommendations awaiting review</p>
        </div>
      </div>

      <div className="paper-card rounded-2xl p-6 sm:p-8">
        <h2 className="text-xl font-medium text-ink">Workspace settings</h2>
        <p className="mt-1.5 text-sm text-ink-muted">
          Adjust your reading level, explanation style, and preferred language, or review active
          devices and linked sign-in providers.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <Link
            to="/profile"
            className="rounded-lg bg-pine px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-pine-hover"
          >
            Edit preferences
          </Link>
          <Link
            to="/sessions"
            className="rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-linen"
          >
            Manage sessions
          </Link>
        </div>
      </div>
    </section>
  );
}
