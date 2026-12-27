import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { AsyncJobResponse, CursorPage, LessonSummary } from "../../types/api";
import { useAuth } from "../auth/AuthContext";

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `topic-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function LessonsPage() {
  const navigate = useNavigate();
  const { ensureCsrf } = useAuth();
  const [lessons, setLessons] = useState<LessonSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [topic, setTopic] = useState("");
  const [title, setTitle] = useState("");
  const [objectivesText, setObjectivesText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const page = await apiRequest<CursorPage<LessonSummary>>("/lessons?limit=20");
        if (active) setLessons(page.items);
      } catch (err) {
        if (active) {
          setErrorMessage(err instanceof ApiError ? err.message : "Failed to load lessons.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  async function handleCreateLesson(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    const cleanTopic = topic.trim();
    if (cleanTopic.length < 3) {
      setErrorMessage("Please enter a topic with at least 3 characters.");
      return;
    }
    const objectives = objectivesText
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (objectives.length > 10) {
      setErrorMessage("Enter at most 10 learning objectives.");
      return;
    }

    setSubmitting(true);
    try {
      const csrf = await ensureCsrf(false);
      const job = await apiRequest<AsyncJobResponse>("/lessons/topic", {
        method: "POST",
        csrfToken: csrf,
        idempotencyKey: generateIdempotencyKey(),
        body: {
          topic: cleanTopic,
          title: title.trim() || undefined,
          learning_objectives: objectives,
        },
      });
      navigate(`/lessons/${job.resource_id}`);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Could not queue lesson generation."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="space-y-8">
      <div className="paper-card rounded-2xl p-8">
        <h1 className="text-3xl font-medium text-ink">Generate a personalized lesson</h1>
        <p className="mt-2 text-sm text-ink-muted">
          Mode A generates baseline educational material and adapts it to your saved learner
          preferences using a bounded multi-agent workflow.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-5 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
          >
            {errorMessage}
          </div>
        ) : null}

        <form onSubmit={handleCreateLesson} className="mt-6 space-y-4">
          <div>
            <label htmlFor="lesson-topic" className="block text-sm font-medium text-ink">
              Topic
            </label>
            <input
              id="lesson-topic"
              type="text"
              required
              minLength={3}
              maxLength={500}
              placeholder="e.g., Binary Search Trees"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-muted/70 focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </div>

          <div>
            <label htmlFor="lesson-title" className="block text-sm font-medium text-ink">
              Optional title
            </label>
            <input
              id="lesson-title"
              type="text"
              maxLength={300}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </div>

          <div>
            <label htmlFor="lesson-objectives" className="block text-sm font-medium text-ink">
              Learning objectives (optional, one per line, max 10)
            </label>
            <textarea
              id="lesson-objectives"
              rows={3}
              value={objectivesText}
              onChange={(e) => setObjectivesText(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-pine px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
          >
            {submitting ? "Queueing…" : "Generate lesson"}
          </button>
        </form>
      </div>

      <div className="paper-card rounded-2xl p-8">
        <h2 className="text-xl font-medium text-ink">Your lessons</h2>
        {loading ? (
          <p className="mt-4 text-sm text-ink-muted">Loading lessons…</p>
        ) : lessons.length === 0 ? (
          <p className="mt-4 text-sm text-ink-muted">
            No lessons yet. Enter a topic above to generate your first lesson.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-paper-border">
            {lessons.map((lesson) => (
              <li key={lesson.id} className="flex items-center justify-between gap-4 py-4">
                <div className="space-y-1">
                  <Link
                    to={`/lessons/${lesson.id}`}
                    className="font-medium text-ink hover:text-pine hover:underline"
                  >
                    {lesson.title}
                  </Link>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                    <span className="rounded-full border border-pine-border bg-pine-soft px-2.5 py-0.5 font-medium text-pine">
                      Status: {lesson.workflow_status}
                    </span>
                    <span className="rounded-full border border-terracotta-border bg-terracotta-soft px-2.5 py-0.5 font-medium text-terracotta">
                      Version v{lesson.current_version_number}
                    </span>
                  </div>
                </div>
                <Link
                  to={`/lessons/${lesson.id}`}
                  className="rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-paper-linen"
                >
                  Open
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
