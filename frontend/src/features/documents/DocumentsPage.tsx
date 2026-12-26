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
      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-2xl font-bold text-slate-900">Upload study material</h1>
        <p className="mt-2 text-sm text-slate-600">
          Mode B accepts PDF and DOCX up to 10 MB (max 50 pages) and UTF-8 TXT up to 2 MB. Files
          are stored privately and parsed in an isolated worker.
        </p>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {errorMessage}
          </div>
        ) : null}

        {statusMessage ? (
          <div
            role="status"
            className="mt-4 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800"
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
          className={`mt-6 rounded-xl border-2 border-dashed p-8 text-center transition ${
            dragging ? "border-slate-900 bg-slate-50" : "border-slate-300 bg-white"
          }`}
        >
          <p className="text-sm text-slate-700">
            Drag and drop a PDF, DOCX, or TXT file here, or choose a file from your device.
          </p>
          <label className="mt-4 inline-block cursor-pointer rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800">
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
            className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
          >
            Extraction {activeJob.status} (step: {activeJob.workflow_step})…
          </div>
        ) : null}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Your documents</h2>
        {loading ? (
          <p className="mt-4 text-sm text-slate-600">Loading documents…</p>
        ) : documents.length === 0 ? (
          <p className="mt-4 text-sm text-slate-600">No uploaded documents yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-200">
            {documents.map((doc) => (
              <li
                key={doc.id}
                className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <p className="font-medium text-slate-900">{doc.original_filename}</p>
                  <p className="text-xs text-slate-500">
                    {doc.file_format.toUpperCase()} · {doc.status} · {doc.section_count} section(s)
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {doc.status === "ready" ? (
                    <button
                      type="button"
                      onClick={() => void handleCreateLesson(doc)}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                    >
                      Personalize lesson
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => void handleDelete(doc)}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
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
