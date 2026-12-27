import { useEffect, useState } from "react";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { DiffBlock, DiffResponse, VersionSummary } from "../../types/api";

const CHANGE_BADGES: Record<DiffBlock["change_type"], { label: string; className: string }> = {
  added: {
    label: "+ Added",
    className: "border-pine-border bg-pine-soft text-pine",
  },
  removed: {
    label: "− Removed",
    className: "border-crimson-border bg-crimson-soft text-crimson",
  },
  modified: {
    label: "~ Modified",
    className: "border-terracotta-border bg-terracotta-soft text-terracotta",
  },
  equal: {
    label: "Unchanged",
    className: "border-paper-border bg-paper-linen text-ink-muted",
  },
};

/**
 * Accessible side-by-side deterministic diff viewer (AC-DIFF-01):
 * - Explicit text labels (+ Added, − Removed, ~ Modified) alongside styling
 * - Pure React text rendering (zero dangerouslySetInnerHTML; scripts/URLs stay inert text)
 */
export function DiffViewer({
  lessonId,
  hasBaseline,
  versions,
  activeVersionId,
}: {
  lessonId: string;
  hasBaseline: boolean;
  versions: VersionSummary[];
  activeVersionId: string;
}) {
  const defaultBase = hasBaseline
    ? "baseline"
    : versions.length > 1 && versions[1]
      ? versions[1].id
      : activeVersionId;

  const [baseKey, setBaseKey] = useState<string>(defaultBase);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const targetId = selectedTargetId ?? activeVersionId;
  const [diff, setDiff] = useState<DiffResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!targetId || !baseKey) return;
    let active = true;
    (async () => {
      try {
        const res = await apiRequest<DiffResponse>(
          `/lessons/${lessonId}/diff?base=${encodeURIComponent(baseKey)}&target=${encodeURIComponent(targetId)}`
        );
        if (active) {
          setDiff(res);
          setErrorMessage(null);
        }
      } catch (err) {
        if (active) {
          setErrorMessage(err instanceof ApiError ? err.message : "Could not load diff.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [lessonId, baseKey, targetId]);

  return (
    <section
      aria-label="Content change diff viewer"
      className="paper-card rounded-2xl p-6 sm:p-8"
    >
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-paper-border pb-4">
        <div>
          <h2 className="text-xl font-medium text-ink">Change diff viewer</h2>
          <p className="mt-1 text-xs text-ink-muted">
            Side-by-side comparison using non-color text labels (+ Added, − Removed, ~ Modified).
          </p>
        </div>

        <div className="flex flex-wrap gap-3 text-sm">
          <label className="flex flex-col gap-1 text-xs font-medium text-ink">
            Base
            <select
              aria-label="Diff base"
              value={baseKey}
              onChange={(e) => {
                setLoading(true);
                setBaseKey(e.target.value);
              }}
              className="rounded-lg border border-paper-border-strong bg-paper-surface px-2.5 py-1.5 text-xs text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              {hasBaseline ? <option value="baseline">Baseline</option> : null}
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version_number}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs font-medium text-ink">
            Target
            <select
              aria-label="Diff target"
              value={targetId}
              onChange={(e) => {
                setLoading(true);
                setSelectedTargetId(e.target.value);
              }}
              className="rounded-lg border border-paper-border-strong bg-paper-surface px-2.5 py-1.5 text-xs text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
            >
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version_number}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {diff ? (
        <p className="mt-4 text-xs text-ink-muted" role="status">
          Summary: +{diff.summary.added_blocks} added · −{diff.summary.removed_blocks} removed · ~
          {diff.summary.modified_blocks} modified
        </p>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-xs text-crimson"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading ? (
        <p className="mt-4 text-sm text-ink-muted">Computing diff…</p>
      ) : diff ? (
        <div className="mt-4 space-y-3">
          {diff.blocks.map((block, idx) => {
            const badge = CHANGE_BADGES[block.change_type];
            return (
              <div
                key={`diff-blk-${idx}`}
                className="rounded-xl border border-paper-border bg-paper-canvas/60 p-3.5"
              >
                <span
                  className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badge.className}`}
                >
                  {badge.label}
                </span>
                <div className="mt-2.5 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-paper-border bg-paper-surface p-3 text-xs text-ink">
                    <p className="mb-1 font-semibold text-ink-muted">Original</p>
                    <p className="whitespace-pre-wrap break-words leading-relaxed">
                      {block.base_text ?? "(none)"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-paper-border bg-paper-surface p-3 text-xs text-ink">
                    <p className="mb-1 font-semibold text-ink-muted">Personalized</p>
                    <p className="whitespace-pre-wrap break-words leading-relaxed">
                      {block.target_text ?? "(removed)"}
                    </p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}
