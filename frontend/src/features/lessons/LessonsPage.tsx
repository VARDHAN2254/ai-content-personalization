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
      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-2xl font-bold text-slate-900">Generate a personalized lesson</h1>
        <p className="mt-2 text-sm text-slate-600">
          Mode A generates baseline educational material and adapts it to your saved learner
          preferences using a bounded multi-agent workflow.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {errorMessage}
          </div>
        ) : null}

        <form onSubmit={handleCreateLesson} className="mt-6 space-y-4">
          <div>
            <label htmlFor="lesson-topic" className="block text-sm font-medium text-slate-700">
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
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </div>

          <div>
            <label htmlFor="lesson-title" className="block text-sm font-medium text-slate-700">
              Optional title
            </label>
            <input
              id="lesson-title"
              type="text"
              maxLength={300}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </div>

          <div>
            <label htmlFor="lesson-objectives" className="block text-sm font-medium text-slate-700">
              Learning objectives (optional, one per line, max 10)
            </label>
            <textarea
              id="lesson-objectives"
              rows={3}
              value={objectivesText}
              onChange={(e) => setObjectivesText(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? "Queueing…" : "Generate lesson"}
          </button>
        </form>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Your lessons</h2>
        {loading ? (
          <p className="mt-4 text-sm text-slate-600">Loading lessons…</p>
        ) : lessons.length === 0 ? (
          <p className="mt-4 text-sm text-slate-600">
            No lessons yet. Enter a topic above to generate your first lesson.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-200">
            {lessons.map((lesson) => (
              <li key={lesson.id} className="flex items-center justify-between gap-4 py-3">
                <div>
                  <Link
                    to={`/lessons/${lesson.id}`}
                    className="font-medium text-slate-900 hover:underline"
                  >
                    {lesson.title}
                  </Link>
                  <p className="text-xs text-slate-500">
                    Status: {lesson.workflow_status} · Version v{lesson.current_version_number}
                  </p>
                </div>
                <Link
                  to={`/lessons/${lesson.id}`}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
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
