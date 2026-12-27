import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type {
  AsyncJobResponse,
  CursorPage,
  LessonDetail,
  PersonalizedVersionDetail,
  VersionSummary,
} from "../../types/api";
import { useAuth } from "../auth/AuthContext";
import { FeedbackPanel } from "../feedback/FeedbackPanel";
import { DiffViewer } from "./DiffViewer";
import { SafeMarkdown } from "./SafeMarkdown";

const ACTIVE_JOB_STATES = new Set(["queued", "running", "retry_scheduled"]);

export function LessonDetailPage() {
  const { lessonId } = useParams<{ lessonId: string }>();
  const { ensureCsrf } = useAuth();

  const [lesson, setLesson] = useState<LessonDetail | null>(null);
  const [job, setJob] = useState<AsyncJobResponse | null>(null);
  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<PersonalizedVersionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadLessonBundle = useCallback(async (refreshJob = true) => {
    if (!lessonId) return;
    const [detail, verPage] = await Promise.all([
      apiRequest<LessonDetail>(`/lessons/${lessonId}`),
      apiRequest<CursorPage<VersionSummary>>(`/lessons/${lessonId}/versions?limit=20`),
    ]);
    setLesson(detail);
    setVersions(verPage.items);
    if (verPage.items.length > 0 && verPage.items[0]) {
      const latestVer = await apiRequest<PersonalizedVersionDetail>(
        `/lessons/${lessonId}/versions/${verPage.items[0].id}`
      );
      setSelectedVersion(latestVer);
    } else {
      setSelectedVersion(null);
    }
    if (!refreshJob) return;
    try {
      const latestJob = await apiRequest<AsyncJobResponse>(`/lessons/${lessonId}/status`);
      setJob(latestJob);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) {
        throw err;
      }
      setJob(null);
    }
  }, [lessonId]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await loadLessonBundle();
      } catch (err) {
        if (active) {
          setErrorMessage(err instanceof ApiError ? err.message : "Failed to load lesson.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [loadLessonBundle]);

  // Poll job status while active (stops cleanly once terminal).
  useEffect(() => {
    if (!job || !ACTIVE_JOB_STATES.has(job.status)) return;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updated = await apiRequest<AsyncJobResponse>(`/jobs/${job.job_id}`);
          setJob(updated);
          if (!ACTIVE_JOB_STATES.has(updated.status)) {
            await loadLessonBundle();
          }
        } catch {
          // Stop noisy transient polling alerts; user can refresh manually.
        }
      })();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [job, loadLessonBundle]);

  async function handleCancelJob() {
    if (!job) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const updated = await apiRequest<AsyncJobResponse>(`/jobs/${job.job_id}/cancel`, {
        method: "POST",
        csrfToken: csrf,
      });
      setJob(updated);
      if (!ACTIVE_JOB_STATES.has(updated.status)) {
        await loadLessonBundle(false);
      }
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not cancel job.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSelectVersion(versionId: string) {
    if (!lessonId) return;
    setErrorMessage(null);
    try {
      const ver = await apiRequest<PersonalizedVersionDetail>(
        `/lessons/${lessonId}/versions/${versionId}`
      );
      setSelectedVersion(ver);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Failed to load lesson version.");
    }
  }

  async function handleMarkComplete() {
    if (!lessonId || !selectedVersion) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      await apiRequest(`/lessons/${lessonId}/progress`, {
        method: "PUT",
        csrfToken: csrf,
        body: {
          status: "completed",
          progress_percent: 100,
          last_viewed_version_id: selectedVersion.id,
        },
      });
      setCompleted(true);
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not update progress.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRePersonalize() {
    if (!lessonId) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const nextJob = await apiRequest<AsyncJobResponse>(`/lessons/${lessonId}/personalize`, {
        method: "POST",
        csrfToken: csrf,
        body: {},
      });
      setJob(nextJob);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Could not queue re-personalization."
      );
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <section aria-busy="true" className="paper-card rounded-2xl p-8 text-sm text-ink-muted">
        Loading lesson…
      </section>
    );
  }

  const activeValidation = selectedVersion?.validation_result ?? lesson?.latest_validation_summary;
  const isJobActive = job !== null && ACTIVE_JOB_STATES.has(job.status);

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-paper-border pb-5">
        <div>
          <Link to="/lessons" className="text-xs font-medium text-pine hover:underline">
            ← Back to lessons
          </Link>
          <h1 className="mt-1.5 text-3xl font-medium text-ink sm:text-4xl">
            {lesson?.title ?? "Lesson"}
          </h1>
          {lesson?.source_document_deleted ? (
            <span className="mt-2 inline-block rounded-full border border-terracotta-border bg-terracotta-soft px-3 py-0.5 text-xs font-medium text-terracotta">
              Source document deleted
            </span>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-2">
          {selectedVersion ? (
            <button
              type="button"
              disabled={busy || completed}
              onClick={() => void handleMarkComplete()}
              className="rounded-lg bg-pine px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
            >
              {completed ? "Completed" : "Mark Complete"}
            </button>
          ) : null}
          {lesson?.baseline_content && !isJobActive ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleRePersonalize()}
              className="rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-linen disabled:opacity-50"
            >
              Re-personalize from baseline
            </button>
          ) : null}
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

      {job && isJobActive ? (
        <div
          role="status"
          aria-live="polite"
          className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-pine-border bg-pine-soft p-5"
        >
          <div>
            <p className="text-sm font-semibold text-pine">
              Generation {job.status} — step: {job.workflow_step}
            </p>
            <p className="text-xs text-ink-muted">
              Attempt {job.attempt_count} of {job.max_attempts}
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleCancelJob()}
            className="rounded-lg border border-pine-border bg-paper-surface px-3 py-1.5 text-xs font-medium text-pine transition-colors hover:bg-paper-linen disabled:opacity-50"
          >
            Cancel job
          </button>
        </div>
      ) : null}

      {job && job.status === "failed" && job.error ? (
        <div
          role="alert"
          className="rounded-xl border border-crimson-border bg-crimson-soft p-5 text-sm text-crimson"
        >
          <p className="font-semibold">{job.error.code}</p>
          <p className="mt-1">{job.error.message}</p>
        </div>
      ) : null}

      {activeValidation ? (
        <div className="rounded-xl border border-pine-border border-l-4 border-l-pine bg-pine-soft p-5 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-ink">
              Validation status: {activeValidation.overall_status}
            </span>
            <span className="text-xs text-ink-muted">
              Attempt {activeValidation.attempt_number}
              {activeValidation.objective_coverage_score !== null
                ? ` · Objective coverage: ${Math.round(activeValidation.objective_coverage_score * 100)}%`
                : ""}
            </span>
          </div>
          <p className="mt-2 text-xs text-ink-muted">{activeValidation.disclaimer}</p>
        </div>
      ) : null}

      {versions.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-ink-muted">Version history:</span>
          {versions.map((ver) => (
            <button
              key={ver.id}
              type="button"
              onClick={() => void handleSelectVersion(ver.id)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                selectedVersion?.id === ver.id
                  ? "bg-pine text-white"
                  : "border border-paper-border-strong bg-paper-surface text-ink hover:bg-paper-linen"
              }`}
            >
              v{ver.version_number}
            </button>
          ))}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="paper-card rounded-2xl p-8 lg:col-span-8">
          {selectedVersion ? (
            <>
              <SafeMarkdown content={selectedVersion.content_markdown} />
              {selectedVersion.structured_sections.length > 0 ? (
                <div className="mt-8 border-t border-paper-border pt-4 text-xs text-ink-muted">
                  <p className="font-semibold text-ink">Source section citations</p>
                  <ul className="mt-2 space-y-1">
                    {selectedVersion.structured_sections.map((sec, idx) => {
                      const heading =
                        typeof sec.heading === "string" ? sec.heading : `Section ${idx + 1}`;
                      const refs = Array.isArray(sec.source_section_indices)
                        ? sec.source_section_indices.filter((x): x is number => typeof x === "number")
                        : [];
                      if (refs.length === 0) return null;
                      return (
                        <li key={`${heading}-${idx}`}>
                          {heading}: section(s) {refs.join(", ")}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}
            </>
          ) : (
            <p className="text-sm text-ink-muted">
              No validated personalized version is available yet.
            </p>
          )}
        </div>

        {selectedVersion && lessonId ? (
          <div className="lg:col-span-4">
            <FeedbackPanel lessonId={lessonId} versionId={selectedVersion.id} />
          </div>
        ) : null}
      </div>

      {selectedVersion && lessonId ? (
        <DiffViewer
          lessonId={lessonId}
          hasBaseline={Boolean(lesson?.baseline_content)}
          versions={versions}
          activeVersionId={selectedVersion.id}
        />
      ) : null}
    </section>
  );
}
