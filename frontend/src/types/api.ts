/**
 * Shared API DTO types synced with contracts/openapi.yaml (BACK-02A).
 * Session secrets are NEVER represented here — HttpOnly cookies carry credentials.
 */

export interface ErrorDetail {
  field?: string;
  issue?: string;
  [key: string]: unknown;
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id: string;
    details: ErrorDetail[];
  };
}

export interface CursorPage<T> {
  items: T[];
  next_cursor: string | null;
  has_more: boolean;
  limit: number;
}

export interface HealthLiveResponse {
  status: "ok";
  timestamp: string;
}

export type JobStatus =
  | "queued"
  | "running"
  | "retry_scheduled"
  | "completed"
  | "failed"
  | "timed_out"
  | "cancelled";

export interface AsyncJobResponse {
  job_id: string;
  resource_type: "lesson" | "document" | "feedback";
  resource_id: string;
  job_type:
    | "topic_personalization"
    | "document_personalization"
    | "re_personalization"
    | "document_extraction"
    | "feedback_analysis";
  status: JobStatus;
  workflow_step: string;
  attempt_count: number;
  max_attempts: number;
  result_version_id?: string | null;
  created_at: string;
  updated_at: string;
  status_url: string;
  cancel_url: string;
  error: { code: string; message: string } | null;
}
