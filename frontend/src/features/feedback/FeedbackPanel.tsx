import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, apiRequest } from "../../services/apiClient";
import type {
  AsyncJobResponse,
  CursorPage,
  FeedbackSummary,
  RespondRecommendationResponse,
  SubmitFeedbackResponse,
} from "../../types/api";
import { useAuth } from "../auth/AuthContext";

const ACTIVE_JOB_STATES = new Set(["queued", "running", "retry_scheduled"]);

function makeIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `fb-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function FeedbackPanel({
  lessonId,
  versionId,
}: {
  lessonId: string;
  versionId: string;
}) {
  const { ensureCsrf } = useAuth();
  const [difficulty, setDifficulty] = useState(3);
  const [clarity, setClarity] = useState(3);
  const [usefulness, setUsefulness] = useState(4);
  const [written, setWritten] = useState("");
  const [entries, setEntries] = useState<FeedbackSummary[]>([]);
  const [analysisJob, setAnalysisJob] = useState<AsyncJobResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadFeedback = useCallback(async () => {
    const page = await apiRequest<CursorPage<FeedbackSummary>>(
      `/lessons/${lessonId}/feedback?limit=20`
    );
    setEntries(page.items);
  }, [lessonId]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const page = await apiRequest<CursorPage<FeedbackSummary>>(
          `/lessons/${lessonId}/feedback?limit=20`
        );
        if (active) setEntries(page.items);
      } catch {
        // Non-blocking initial load.
      }
    })();
    return () => {
      active = false;
    };
  }, [lessonId]);

  useEffect(() => {
    if (!analysisJob || !ACTIVE_JOB_STATES.has(analysisJob.status)) return;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updated = await apiRequest<AsyncJobResponse>(`/jobs/${analysisJob.job_id}`);
          setAnalysisJob(updated);
          if (!ACTIVE_JOB_STATES.has(updated.status)) {
            await loadFeedback();
          }
        } catch {
          // Keep UI resilient.
        }
      })();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [analysisJob, loadFeedback]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const res = await apiRequest<SubmitFeedbackResponse>(
        `/lessons/${lessonId}/versions/${versionId}/feedback`,
        {
          method: "POST",
          csrfToken: csrf,
          idempotencyKey: makeIdempotencyKey(),
          body: {
            difficulty_rating: difficulty,
            clarity_rating: clarity,
            usefulness_rating: usefulness,
            written_feedback: written.trim() || null,
          },
        }
      );
      setAnalysisJob(res.analysis_job);
      setWritten("");
      setStatusMessage("Feedback saved. Analyzing recommendation asynchronously…");
      await loadFeedback();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not submit feedback.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRespond(feedbackId: string, action: "accept" | "dismiss") {
    setBusyId(feedbackId);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const res = await apiRequest<RespondRecommendationResponse>(
        `/feedback/${feedbackId}/recommendation/respond`,
        {
          method: "POST",
          csrfToken: csrf,
          body: { action },
        }
      );
      setStatusMessage(
        res.recommendation_status === "accepted"
          ? "Recommendation applied to your learning preferences."
          : "Recommendation dismissed. Your preferences were not changed."
      );
      await loadFeedback();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not respond to recommendation.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="paper-card space-y-5 rounded-2xl p-6">
      <div>
        <h2 className="text-xl font-medium text-ink">Lesson feedback</h2>
        <p className="mt-1 text-xs leading-relaxed text-ink-muted">
          Your preferences are never modified automatically. Any recommendation requires your
          explicit confirmation.
        </p>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-xs text-crimson"
        >
          {errorMessage}
        </div>
      ) : null}

      {statusMessage ? (
        <div
          role="status"
          className="rounded-lg border border-pine-border bg-pine-soft px-4 py-3 text-xs text-pine"
        >
          {statusMessage}
        </div>
      ) : null}

      {analysisJob && ACTIVE_JOB_STATES.has(analysisJob.status) ? (
        <p role="status" className="text-xs font-medium text-terracotta">
          Feedback analysis {analysisJob.status}…
        </p>
      ) : null}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
          <label className="text-xs font-medium text-ink">
            Difficulty (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={difficulty}
              onChange={(e) => setDifficulty(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3 py-1.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </label>
          <label className="text-xs font-medium text-ink">
            Clarity (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={clarity}
              onChange={(e) => setClarity(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3 py-1.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </label>
          <label className="text-xs font-medium text-ink">
            Usefulness (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={usefulness}
              onChange={(e) => setUsefulness(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3 py-1.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </label>
        </div>

        <label className="block text-xs font-medium text-ink">
          Written feedback (optional)
          <textarea
            rows={3}
            maxLength={2000}
            value={written}
            onChange={(e) => setWritten(e.target.value)}
            placeholder="Share what felt too dense, too brief, or helpful…"
            className="mt-1 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted/70 focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
          />
        </label>

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg bg-pine px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
        >
          {submitting ? "Submitting…" : "Submit feedback"}
        </button>
      </form>

      {entries.length > 0 ? (
        <ul className="divide-y divide-paper-border border-t border-paper-border pt-2">
          {entries.map((item) => {
            const recSummary =
              item.recommended_changes && typeof item.recommended_changes.summary === "string"
                ? item.recommended_changes.summary
                : null;
            return (
              <li key={item.id} className="space-y-2 py-3 text-xs">
                <p className="font-medium text-ink">
                  Difficulty {item.difficulty_rating}/5 · Clarity {item.clarity_rating}/5 ·
                  Usefulness {item.usefulness_rating}/5
                </p>
                <p className="text-ink-muted">Status: {item.recommendation_status}</p>
                {item.written_feedback ? (
                  <p className="text-ink-muted">{item.written_feedback}</p>
                ) : null}
                {item.recommendation_status === "pending_review" ? (
                  <div className="rounded-lg border border-terracotta-border bg-terracotta-soft p-3">
                    <p className="font-medium text-terracotta">
                      {recSummary ?? "A preference update recommendation is ready for review."}
                    </p>
                    <div className="mt-2.5 flex gap-2">
                      <button
                        type="button"
                        disabled={busyId === item.id}
                        onClick={() => void handleRespond(item.id, "accept")}
                        className="rounded-md bg-pine px-3 py-1 font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
                      >
                        Accept
                      </button>
                      <button
                        type="button"
                        disabled={busyId === item.id}
                        onClick={() => void handleRespond(item.id, "dismiss")}
                        className="rounded-md border border-paper-border-strong bg-paper-surface px-3 py-1 font-medium text-ink transition-colors hover:bg-paper-linen disabled:opacity-50"
                      >
                        Dismiss
                      </button>
                    </div>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
