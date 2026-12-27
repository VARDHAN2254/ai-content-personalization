import { useEffect, useState } from "react";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { DiffBlock, DiffResponse, VersionSummary } from "../../types/api";

const CHANGE_BADGES: Record<DiffBlock["change_type"], { label: string; className: string }> = {
  added: { label: "+ Added", className: "bg-green-100 text-green-900 border-green-300" },
  removed: { label: "− Removed", className: "bg-red-100 text-red-900 border-red-300" },
  modified: { label: "~ Modified", className: "bg-amber-100 text-amber-900 border-amber-300" },
  equal: { label: "Unchanged", className: "bg-slate-100 text-slate-700 border-slate-300" },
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
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Change diff viewer</h2>
          <p className="text-xs text-slate-600">
            Side-by-side comparison using non-color text labels (+ Added, − Removed, ~ Modified).
          </p>
        </div>

        <div className="flex flex-wrap gap-3 text-sm">
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
            Base
            <select
              aria-label="Diff base"
              value={baseKey}
              onChange={(e) => {
                setLoading(true);
                setBaseKey(e.target.value);
              }}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900"
            >
              {hasBaseline ? <option value="baseline">Baseline</option> : null}
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version_number}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
            Target
            <select
              aria-label="Diff target"
              value={targetId}
              onChange={(e) => {
                setLoading(true);
                setSelectedTargetId(e.target.value);
              }}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900"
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
        <p className="mt-3 text-xs text-slate-600" role="status">
          Summary: +{diff.summary.added_blocks} added · −{diff.summary.removed_blocks} removed · ~
          {diff.summary.modified_blocks} modified
        </p>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading ? (
        <p className="mt-4 text-sm text-slate-600">Computing diff…</p>
      ) : diff ? (
        <div className="mt-4 space-y-3">
          {diff.blocks.map((block, idx) => {
            const badge = CHANGE_BADGES[block.change_type];
            return (
              <div
                key={`diff-blk-${idx}`}
                className="rounded-lg border border-slate-200 p-3"
              >
                <span
                  className={`inline-block rounded border px-2 py-0.5 text-xs font-semibold ${badge.className}`}
                >
                  {badge.label}
                </span>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <div className="rounded bg-slate-50 p-3 text-xs text-slate-800">
                    <p className="mb-1 font-semibold text-slate-500">Original</p>
                    <p className="whitespace-pre-wrap break-words">
                      {block.base_text ?? "(none)"}
                    </p>
                  </div>
                  <div className="rounded bg-slate-50 p-3 text-xs text-slate-800">
                    <p className="mb-1 font-semibold text-slate-500">Personalized</p>
                    <p className="whitespace-pre-wrap break-words">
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
