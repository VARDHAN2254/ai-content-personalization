import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../../src/app/App";
import { SafeMarkdown } from "../../src/features/lessons/SafeMarkdown";
import { setCsrfToken } from "../../src/services/apiClient";

function mockJsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Phase 4 Mode A Lessons UI & SafeMarkdown", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    window.localStorage.clear();
    setCsrfToken(null);
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders safe markdown, escapes raw HTML scripts, and blocks javascript: URLs", () => {
    const { container } = render(
      <SafeMarkdown
        content={[
          "# Safe Heading",
          "",
          "<script>alert('xss')</script>",
          "",
          "Check [evil](javascript:alert(1)) and [docs](https://example.com/guide).",
        ].join("\n")}
      />
    );

    expect(screen.getByRole("heading", { name: "Safe Heading" })).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText(/<script>alert/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "evil" })).not.toBeInTheDocument();
    const safeLink = screen.getByRole("link", { name: "docs" });
    expect(safeLink).toHaveAttribute("href", "https://example.com/guide");
    expect(safeLink).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("submits topic lesson with CSRF and Idempotency-Key headers", async () => {
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse(200, {
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "learner@example.com",
            display_name: "Ada",
            role: "learner",
            status: "active",
            email_verified: true,
            created_at: "2026-12-26T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        });
      }
      if (url.endsWith("/auth/csrf")) {
        return mockJsonResponse(200, { csrf_token: "csrf_mode_a" });
      }
      if (url.includes("/lessons?limit=20")) {
        return mockJsonResponse(200, { items: [], next_cursor: null, has_more: false, limit: 20 });
      }
      if (url.endsWith("/lessons/topic") && init?.method === "POST") {
        return mockJsonResponse(202, {
          job_id: "job-1",
          resource_type: "lesson",
          resource_id: "lesson-1",
          job_type: "topic_personalization",
          status: "queued",
          workflow_step: "pending",
          attempt_count: 0,
          max_attempts: 3,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
          status_url: "/api/v1/jobs/job-1",
          cancel_url: "/api/v1/jobs/job-1/cancel",
          error: null,
        });
      }
      if (url.endsWith("/lessons/lesson-1")) {
        return mockJsonResponse(200, {
          id: "lesson-1",
          source_type: "topic",
          title: "Binary Search Trees",
          workflow_status: "pending",
          current_version_number: 0,
          source_document_deleted: false,
          baseline_content: null,
          latest_validation_summary: null,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
        });
      }
      if (url.includes("/lessons/lesson-1/versions")) {
        return mockJsonResponse(200, { items: [], next_cursor: null, has_more: false, limit: 20 });
      }
      if (url.endsWith("/lessons/lesson-1/status")) {
        return mockJsonResponse(200, {
          job_id: "job-1",
          resource_type: "lesson",
          resource_id: "lesson-1",
          job_type: "topic_personalization",
          status: "queued",
          workflow_step: "pending",
          attempt_count: 0,
          max_attempts: 3,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
          status_url: "/api/v1/jobs/job-1",
          cancel_url: "/api/v1/jobs/job-1/cancel",
          error: null,
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/lessons"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByLabelText(/^topic$/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/^topic$/i), {
      target: { value: "Binary Search Trees" },
    });
    fireEvent.click(screen.getByRole("button", { name: /generate lesson/i }));

    await waitFor(() => {
      expect(screen.getByText(/generation queued/i)).toBeInTheDocument();
    });

    const postCall = fetchMock.mock.calls.find(
      ([url, init]) => String(url).endsWith("/lessons/topic") && init?.method === "POST"
    );
    const headers = postCall?.[1]?.headers as Record<string, string>;
    expect(headers["X-CSRF-Token"]).toBe("csrf_mode_a");
    expect(headers["Idempotency-Key"]).toBeTruthy();
  });

  it("supports cancelling active job and switching lesson versions with disclaimer", async () => {
    let jobCancelled = false;
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse(200, {
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "learner@example.com",
            display_name: "Ada",
            role: "learner",
            status: "active",
            email_verified: true,
            created_at: "2026-12-26T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        });
      }
      if (url.endsWith("/auth/csrf")) {
        return mockJsonResponse(200, { csrf_token: "csrf_detail" });
      }
      if (url.endsWith("/lessons/l1")) {
        return mockJsonResponse(200, {
          id: "l1",
          source_type: "topic",
          title: "Recursion",
          workflow_status: "adapting",
          current_version_number: 2,
          source_document_deleted: false,
          baseline_content: "# Recursion",
          latest_validation_summary: null,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
        });
      }
      if (url.endsWith("/lessons/l1/status")) {
        return mockJsonResponse(200, {
          job_id: "j9",
          resource_type: "lesson",
          resource_id: "l1",
          job_type: "re_personalization",
          status: jobCancelled ? "cancelled" : "running",
          workflow_step: jobCancelled ? "cancelled" : "adapting",
          attempt_count: 1,
          max_attempts: 3,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
          status_url: "/api/v1/jobs/j9",
          cancel_url: "/api/v1/jobs/j9/cancel",
          error: null,
        });
      }
      if (url.endsWith("/jobs/j9/cancel") && init?.method === "POST") {
        jobCancelled = true;
        return mockJsonResponse(200, {
          job_id: "j9",
          resource_type: "lesson",
          resource_id: "l1",
          job_type: "re_personalization",
          status: "cancelled",
          workflow_step: "cancelled",
          attempt_count: 1,
          max_attempts: 3,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
          status_url: "/api/v1/jobs/j9",
          cancel_url: "/api/v1/jobs/j9/cancel",
          error: null,
        });
      }
      if (url.includes("/lessons/l1/versions?limit=20")) {
        return mockJsonResponse(200, {
          items: [
            {
              id: "v2",
              lesson_id: "l1",
              version_number: 2,
              revision_count: 0,
              preference_snapshot: {},
              created_at: "2026-12-26T00:02:00Z",
            },
            {
              id: "v1",
              lesson_id: "l1",
              version_number: 1,
              revision_count: 0,
              preference_snapshot: {},
              created_at: "2026-12-26T00:00:00Z",
            },
          ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        });
      }
      if (url.endsWith("/lessons/l1/versions/v2")) {
        return mockJsonResponse(200, {
          id: "v2",
          lesson_id: "l1",
          version_number: 2,
          revision_count: 0,
          preference_snapshot: {},
          content_markdown: "# Recursion v2\n\nUpdated explanation.",
          structured_sections: [],
          validation_result: {
            workflow_run_id: "r2",
            attempt_number: 1,
            overall_status: "passed",
            objective_coverage_score: 1.0,
            source_consistency_score: 1.0,
            difficulty_alignment_score: 0.9,
            checks: [],
            unsupported_claims: [],
            disclaimer: "Automated checks do not guarantee factual accuracy.",
            created_at: "2026-12-26T00:02:00Z",
          },
          created_at: "2026-12-26T00:02:00Z",
        });
      }
      if (url.endsWith("/lessons/l1/versions/v1")) {
        return mockJsonResponse(200, {
          id: "v1",
          lesson_id: "l1",
          version_number: 1,
          revision_count: 0,
          preference_snapshot: {},
          content_markdown: "# Recursion v1\n\nInitial explanation.",
          structured_sections: [],
          validation_result: null,
          created_at: "2026-12-26T00:00:00Z",
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/lessons/l1"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /cancel job/i })).toBeInTheDocument();
      expect(screen.getByText(/do not guarantee factual accuracy/i)).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Recursion v2" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /cancel job/i }));
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /cancel job/i })).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "v1" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Recursion v1" })).toBeInTheDocument();
    });
  });
});
