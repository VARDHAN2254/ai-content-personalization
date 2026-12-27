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
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-6">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Lesson feedback</h2>
        <p className="text-xs text-slate-600">
          Your preferences are never modified automatically. Any recommendation requires your
          explicit confirmation.
        </p>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800"
        >
          {errorMessage}
        </div>
      ) : null}

      {statusMessage ? (
        <div
          role="status"
          className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-xs text-blue-800"
        >
          {statusMessage}
        </div>
      ) : null}

      {analysisJob && ACTIVE_JOB_STATES.has(analysisJob.status) ? (
        <p role="status" className="text-xs text-amber-800">
          Feedback analysis {analysisJob.status}…
        </p>
      ) : null}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="text-xs font-medium text-slate-700">
            Difficulty (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={difficulty}
              onChange={(e) => setDifficulty(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Clarity (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={clarity}
              onChange={(e) => setClarity(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Usefulness (1–5)
            <input
              type="number"
              min={1}
              max={5}
              value={usefulness}
              onChange={(e) => setUsefulness(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
            />
          </label>
        </div>

        <label className="block text-xs font-medium text-slate-700">
          Written feedback (optional)
          <textarea
            rows={3}
            maxLength={2000}
            value={written}
            onChange={(e) => setWritten(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
          />
        </label>

        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {submitting ? "Submitting…" : "Submit feedback"}
        </button>
      </form>

      {entries.length > 0 ? (
        <ul className="divide-y divide-slate-200 border-t border-slate-200 pt-2">
          {entries.map((item) => {
            const recSummary =
              item.recommended_changes && typeof item.recommended_changes.summary === "string"
                ? item.recommended_changes.summary
                : null;
            return (
              <li key={item.id} className="py-3 text-xs space-y-2">
                <p className="text-slate-700">
                  Difficulty {item.difficulty_rating}/5 · Clarity {item.clarity_rating}/5 ·
                  Usefulness {item.usefulness_rating}/5 · Status: {item.recommendation_status}
                </p>
                {item.written_feedback ? (
                  <p className="text-slate-600">{item.written_feedback}</p>
                ) : null}
                {item.recommendation_status === "pending_review" ? (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                    <p className="font-medium text-amber-900">
                      {recSummary ?? "A preference update recommendation is ready for review."}
                    </p>
                    <div className="mt-2 flex gap-2">
                      <button
                        type="button"
                        disabled={busyId === item.id}
                        onClick={() => void handleRespond(item.id, "accept")}
                        className="rounded bg-slate-900 px-3 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        Accept
                      </button>
                      <button
                        type="button"
                        disabled={busyId === item.id}
                        onClick={() => void handleRespond(item.id, "dismiss")}
                        className="rounded border border-slate-300 bg-white px-3 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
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
