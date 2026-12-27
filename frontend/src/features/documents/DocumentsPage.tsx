import { useCallback, useEffect, useState, type ChangeEvent, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { AsyncJobResponse, CursorPage, DocumentSummary } from "../../types/api";
import { useAuth } from "../auth/AuthContext";

const ACTIVE_JOB_STATES = new Set(["queued", "running", "retry_scheduled"]);
const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt"];
const MAX_PDF_DOCX_BYTES = 10 * 1024 * 1024;
const MAX_TXT_BYTES = 2 * 1024 * 1024;

function validateClientHint(file: File): string | null {
  const lower = file.name.toLowerCase();
  const ext = ALLOWED_EXTENSIONS.find((e) => lower.endsWith(e));
  if (!ext) {
    return "Supported file types: .pdf, .docx, and .txt.";
  }
  const limit = ext === ".txt" ? MAX_TXT_BYTES : MAX_PDF_DOCX_BYTES;
  if (file.size === 0) {
    return "Selected file is empty.";
  }
  if (file.size > limit) {
    return ext === ".txt"
      ? "TXT files must be 2 MB or smaller."
      : "PDF and DOCX files must be 10 MB or smaller.";
  }
  return null;
}

function makeIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `doc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function statusPillClass(status: string): string {
  if (status === "ready") {
    return "border-pine-border bg-pine-soft text-pine";
  }
  if (status === "failed") {
    return "border-crimson-border bg-crimson-soft text-crimson";
  }
  return "border-terracotta-border bg-terracotta-soft text-terracotta";
}

export function DocumentsPage() {
  const navigate = useNavigate();
  const { ensureCsrf } = useAuth();
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [activeJob, setActiveJob] = useState<AsyncJobResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    const page = await apiRequest<CursorPage<DocumentSummary>>("/documents?limit=20");
    setDocuments(page.items);
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const page = await apiRequest<CursorPage<DocumentSummary>>("/documents?limit=20");
        if (active) setDocuments(page.items);
      } catch (err) {
        if (active) {
          setErrorMessage(err instanceof ApiError ? err.message : "Failed to load documents.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!activeJob || !ACTIVE_JOB_STATES.has(activeJob.status)) return;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updated = await apiRequest<AsyncJobResponse>(`/jobs/${activeJob.job_id}`);
          setActiveJob(updated);
          if (!ACTIVE_JOB_STATES.has(updated.status)) {
            await loadDocuments();
          }
        } catch {
          // Keep UI stable on transient polling errors.
        }
      })();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeJob, loadDocuments]);

  async function handleFileUpload(file: File) {
    setErrorMessage(null);
    setStatusMessage(null);
    const hintError = validateClientHint(file);
    if (hintError) {
      setErrorMessage(hintError);
      return;
    }

    setUploading(true);
    try {
      const csrf = await ensureCsrf(false);
      const formData = new FormData();
      formData.append("file", file);
      const result = await apiRequest<DocumentSummary | AsyncJobResponse>("/documents", {
        method: "POST",
        csrfToken: csrf,
        idempotencyKey: makeIdempotencyKey(),
        body: formData,
      });

      if ("job_id" in result) {
        setActiveJob(result);
        setStatusMessage("Document uploaded. Extraction queued asynchronously.");
      } else {
        setStatusMessage(`"${result.original_filename}" is ready (${result.section_count} section(s)).`);
        await loadDocuments();
      }
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Document upload failed.");
    } finally {
      setUploading(false);
    }
  }

  function onFileInputChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) void handleFileUpload(file);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) void handleFileUpload(file);
  }

  async function handleCreateLesson(doc: DocumentSummary) {
    setErrorMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      const job = await apiRequest<AsyncJobResponse>("/lessons/from-document", {
        method: "POST",
        csrfToken: csrf,
        idempotencyKey: makeIdempotencyKey(),
        body: { document_id: doc.id },
      });
      navigate(`/lessons/${job.resource_id}`);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Could not create lesson from document."
      );
    }
  }

  async function handleDelete(doc: DocumentSummary) {
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const csrf = await ensureCsrf(false);
      await apiRequest<void>(`/documents/${doc.id}`, {
        method: "DELETE",
        csrfToken: csrf,
      });
      setStatusMessage(
        `Deleted "${doc.original_filename}". Existing lessons keep their saved baseline snapshot.`
      );
      await loadDocuments();
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : "Could not delete document.");
    }
  }

  return (
    <section className="space-y-8">
      <div className="paper-card rounded-2xl p-8">
        <h1 className="text-3xl font-medium text-ink">Upload study material</h1>
        <p className="mt-2 text-sm text-ink-muted">
          Mode B accepts PDF and DOCX up to 10 MB (max 50 pages) and UTF-8 TXT up to 2 MB. Files
          are stored privately and parsed in an isolated worker.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-5 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
          >
            {errorMessage}
          </div>
        ) : null}

        {statusMessage ? (
          <div
            role="status"
            className="mt-5 rounded-lg border border-pine-border bg-pine-soft px-4 py-3 text-sm text-pine"
          >
            {statusMessage}
          </div>
        ) : null}

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`mt-6 rounded-xl border-2 border-dashed p-10 text-center transition-colors ${
            dragging
              ? "border-pine bg-pine-soft/50"
              : "border-paper-border-strong bg-paper-linen/40"
          }`}
        >
          <p className="text-sm text-ink-muted">
            Drag and drop a PDF, DOCX, or TXT file here, or choose a file from your device.
          </p>
          <label className="mt-4 inline-block cursor-pointer rounded-lg bg-pine px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover">
            <span>{uploading ? "Uploading…" : "Choose file"}</span>
            <input
              type="file"
              accept=".pdf,.docx,.txt"
              disabled={uploading}
              onChange={onFileInputChange}
              className="sr-only"
            />
          </label>
        </div>

        {activeJob && ACTIVE_JOB_STATES.has(activeJob.status) ? (
          <div
            role="status"
            aria-live="polite"
            className="mt-5 rounded-lg border border-terracotta-border bg-terracotta-soft px-4 py-3 text-sm text-terracotta"
          >
            Extraction {activeJob.status} (step: {activeJob.workflow_step})…
          </div>
        ) : null}
      </div>

      <div className="paper-card rounded-2xl p-8">
        <h2 className="text-xl font-medium text-ink">Your documents</h2>
        {loading ? (
          <p className="mt-4 text-sm text-ink-muted">Loading documents…</p>
        ) : documents.length === 0 ? (
          <p className="mt-4 text-sm text-ink-muted">No uploaded documents yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-paper-border">
            {documents.map((doc) => (
              <li
                key={doc.id}
                className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <p className="font-medium text-ink">{doc.original_filename}</p>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                    <span className="rounded bg-paper-linen px-2 py-0.5 font-medium text-ink">
                      {doc.file_format.toUpperCase()}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 font-medium capitalize ${statusPillClass(doc.status)}`}
                    >
                      {doc.status}
                    </span>
                    <span>{doc.section_count} section(s)</span>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  {doc.status === "ready" ? (
                    <button
                      type="button"
                      onClick={() => void handleCreateLesson(doc)}
                      className="rounded-lg bg-pine px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-pine-hover"
                    >
                      Personalize lesson
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => void handleDelete(doc)}
                    className="rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-1.5 text-xs font-medium text-crimson transition-colors hover:bg-crimson-soft"
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
