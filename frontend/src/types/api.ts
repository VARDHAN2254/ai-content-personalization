/**
 * Shared API DTO types synced with contracts/openapi.yaml (BACK-02A / Phase 3).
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

export type UserRole = "learner" | "admin";
export type UserStatus = "active" | "pending_verification" | "suspended" | "deleted";
export type OtpPurpose = "login" | "email_verification" | "account_recovery";
export type LearningLevel = "beginner" | "intermediate" | "advanced";
export type ExplanationStyle =
  | "concise"
  | "step_by_step"
  | "analogy_rich"
  | "socratic"
  | "example_driven";
export type ContentLength = "short" | "medium" | "long";

export interface CsrfResponse {
  csrf_token: string;
}

export interface MessageResponse {
  message: string;
}

export interface UserSummary {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  status: UserStatus;
  email_verified: boolean;
  created_at: string;
}

export interface AuthMeResponse {
  user: UserSummary;
  linked_providers: string[];
}

export interface SessionSummary {
  session_handle_id: string;
  is_current: boolean;
  user_agent_summary: string | null;
  created_at: string;
  last_seen_at: string;
  idle_expires_at: string;
  absolute_expires_at: string;
}

export interface RevokeAllResponse {
  revoked_count: number;
}

export interface LearnerProfile {
  display_name: string;
  learning_level: LearningLevel;
  explanation_style: ExplanationStyle;
  preferred_language: string;
  content_length: ContentLength;
  learning_objectives: string[];
  onboarding_completed: boolean;
  updated_at: string;
}

export interface LearnerProfileUpdate {
  display_name?: string;
  learning_level: LearningLevel;
  explanation_style: ExplanationStyle;
  preferred_language: string;
  content_length: ContentLength;
  learning_objectives: string[];
}

export interface LessonSummary {
  id: string;
  source_type: string;
  title: string;
  workflow_status: string;
  current_version_number: number;
  source_document_deleted: boolean;
  created_at: string;
  updated_at: string;
}

export interface DocumentSummary {
  id: string;
  original_filename: string;
  file_format: string;
  file_size_bytes: number;
  page_count: number | null;
  section_count: number;
  char_count: number;
  status: string;
  error_code: string | null;
  created_at: string;
}

export interface FeedbackSummary {
  id: string;
  lesson_id: string;
  personalized_version_id: string;
  difficulty_rating: number;
  clarity_rating: number;
  usefulness_rating: number;
  written_feedback: string | null;
  recommended_changes: Record<string, unknown> | null;
  recommendation_status: string;
  recommendation_responded_at: string | null;
  created_at: string;
}

export interface DashboardResponse {
  profile: LearnerProfile;
  stats: Record<string, number>;
  recent_lessons: LessonSummary[];
  recent_documents: DocumentSummary[];
  pending_recommendations: FeedbackSummary[];
}

export type ValidationOverallStatus = "passed" | "passed_with_warnings" | "failed";

export interface ValidationCheckDto {
  check_name: string;
  kind: "deterministic" | "ai_assisted";
  passed: boolean;
  severity: "info" | "warning" | "error";
  message: string;
}

export interface UnsupportedClaimDto {
  section_index: number;
  excerpt: string;
  reason: string;
  severity: "low" | "high";
}

export interface ValidationSummary {
  workflow_run_id: string;
  attempt_number: number;
  overall_status: ValidationOverallStatus;
  objective_coverage_score: number | null;
  source_consistency_score: number | null;
  difficulty_alignment_score: number | null;
  checks: ValidationCheckDto[];
  unsupported_claims: UnsupportedClaimDto[];
  disclaimer: string;
  created_at: string;
}

export interface LessonDetail extends LessonSummary {
  baseline_content: string | null;
  latest_validation_summary: ValidationSummary | null;
}

export interface VersionSummary {
  id: string;
  lesson_id: string;
  version_number: number;
  revision_count: number;
  preference_snapshot: Record<string, unknown>;
  created_at: string;
}

export interface PersonalizedVersionDetail extends VersionSummary {
  content_markdown: string;
  structured_sections: Record<string, unknown>[];
  validation_result: ValidationSummary | null;
}

export interface CreateTopicLessonPayload {
  topic: string;
  title?: string;
  learning_objectives?: string[];
}

export interface DiffSegment {
  op: "equal" | "insert" | "delete";
  text: string;
}

export interface DiffBlock {
  change_type: "equal" | "added" | "removed" | "modified";
  base_text: string | null;
  target_text: string | null;
  segments: DiffSegment[];
}

export interface DiffResponse {
  lesson_id: string;
  base: Record<string, unknown>;
  target: Record<string, unknown>;
  summary: {
    added_blocks: number;
    removed_blocks: number;
    modified_blocks: number;
  };
  blocks: DiffBlock[];
  preference_snapshot: Record<string, unknown>;
  validation_status: ValidationOverallStatus;
}

export interface SubmitFeedbackResponse {
  feedback: FeedbackSummary;
  analysis_job: AsyncJobResponse;
}

export interface RespondRecommendationResponse {
  feedback_id: string;
  recommendation_status: "accepted" | "dismissed";
  updated_profile?: LearnerProfile | null;
}

export type ProgressStatus = "not_started" | "in_progress" | "completed";

export interface ProgressRecord {
  lesson_id: string;
  status: ProgressStatus;
  progress_percent: number;
  last_viewed_version_id: string | null;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}
