import { useEffect, useState, type FormEvent } from "react";
import { ApiError, apiRequest } from "../../services/apiClient";
import type {
  ContentLength,
  ExplanationStyle,
  LearnerProfile,
  LearningLevel,
} from "../../types/api";
import { useAuth } from "../auth/AuthContext";

const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "es", label: "Spanish" },
  { code: "fr", label: "French" },
  { code: "de", label: "German" },
  { code: "hi", label: "Hindi" },
  { code: "pt", label: "Portuguese" },
  { code: "ja", label: "Japanese" },
  { code: "zh", label: "Chinese" },
];

export function ProfilePage() {
  const { ensureCsrf } = useAuth();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const [displayName, setDisplayName] = useState("");
  const [learningLevel, setLearningLevel] = useState<LearningLevel>("beginner");
  const [explanationStyle, setExplanationStyle] = useState<ExplanationStyle>("step_by_step");
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [contentLength, setContentLength] = useState<ContentLength>("medium");
  const [objectivesText, setObjectivesText] = useState("");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const profile = await apiRequest<LearnerProfile>("/profile");
        if (!active) return;
        setDisplayName(profile.display_name);
        setLearningLevel(profile.learning_level);
        setExplanationStyle(profile.explanation_style);
        setPreferredLanguage(profile.preferred_language);
        setContentLength(profile.content_length);
        setObjectivesText(profile.learning_objectives.join("\n"));
      } catch (err) {
        if (!active) return;
        setErrorMessage(
          err instanceof ApiError ? err.message : "Failed to load learner preferences."
        );
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);
    const objectives = objectivesText
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (objectives.length > 10) {
      setErrorMessage("Enter at most 10 learning objectives.");
      return;
    }
    if (objectives.some((line) => line.length > 200)) {
      setErrorMessage("Each learning objective must be at most 200 characters.");
      return;
    }

    setSaving(true);
    try {
      const csrf = await ensureCsrf(false);
      const updated = await apiRequest<LearnerProfile>("/profile", {
        method: "PUT",
        csrfToken: csrf,
        body: {
          display_name: displayName.trim() || undefined,
          learning_level: learningLevel,
          explanation_style: explanationStyle,
          preferred_language: preferredLanguage,
          content_length: contentLength,
          learning_objectives: objectives,
        },
      });
      setDisplayName(updated.display_name);
      setObjectivesText(updated.learning_objectives.join("\n"));
      setSuccessMessage("Learning preferences saved.");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Could not save learning preferences."
      );
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <section aria-busy="true" className="paper-card rounded-2xl p-8 text-sm text-ink-muted">
        Loading preferences…
      </section>
    );
  }

  return (
    <section className="paper-card mx-auto max-w-2xl rounded-2xl p-8">
      <h1 className="text-3xl font-medium text-ink">Learning preferences</h1>
      <p className="mt-2 text-sm text-ink-muted">
        Customize how generated and uploaded study materials are adapted to you.
      </p>

      {errorMessage ? (
        <div
          role="alert"
          className="mt-5 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
        >
          {errorMessage}
        </div>
      ) : null}

      {successMessage ? (
        <div
          role="status"
          className="mt-5 rounded-lg border border-pine-border bg-pine-soft px-4 py-3 text-sm text-pine"
        >
          {successMessage}
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-6 space-y-5">
        <div>
          <label htmlFor="pref-display-name" className="block text-sm font-medium text-ink">
            Display name
          </label>
          <input
            id="pref-display-name"
            type="text"
            maxLength={120}
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="pref-level" className="block text-sm font-medium text-ink">
              Learning level
            </label>
            <select
              id="pref-level"
              value={learningLevel}
              onChange={(e) => setLearningLevel(e.target.value as LearningLevel)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>
          </div>

          <div>
            <label htmlFor="pref-style" className="block text-sm font-medium text-ink">
              Explanation style
            </label>
            <select
              id="pref-style"
              value={explanationStyle}
              onChange={(e) => setExplanationStyle(e.target.value as ExplanationStyle)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              <option value="concise">Concise</option>
              <option value="step_by_step">Step by step</option>
              <option value="analogy_rich">Analogy rich</option>
              <option value="socratic">Socratic</option>
              <option value="example_driven">Example driven</option>
            </select>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="pref-language" className="block text-sm font-medium text-ink">
              Preferred language
            </label>
            <select
              id="pref-language"
              value={preferredLanguage}
              onChange={(e) => setPreferredLanguage(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              {LANGUAGES.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="pref-length" className="block text-sm font-medium text-ink">
              Content length
            </label>
            <select
              id="pref-length"
              value={contentLength}
              onChange={(e) => setContentLength(e.target.value as ContentLength)}
              className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              <option value="short">Short</option>
              <option value="medium">Medium</option>
              <option value="long">Long</option>
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="pref-objectives" className="block text-sm font-medium text-ink">
            Learning objectives (one per line, max 10)
          </label>
          <textarea
            id="pref-objectives"
            rows={4}
            value={objectivesText}
            onChange={(e) => setObjectivesText(e.target.value)}
            className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
          />
        </div>

        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-pine px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save preferences"}
        </button>
      </form>
    </section>
  );
}
