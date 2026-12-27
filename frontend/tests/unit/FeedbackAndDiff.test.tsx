import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../../src/features/auth/AuthContext";
import { FeedbackPanel } from "../../src/features/feedback/FeedbackPanel";
import { DiffViewer } from "../../src/features/lessons/DiffViewer";
import { setCsrfToken } from "../../src/services/apiClient";

function mockJsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Phase 6 DiffViewer & FeedbackPanel", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    window.localStorage.clear();
    setCsrfToken("csrf_p6");
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders non-color diff labels and escapes XSS/javascript: payloads", async () => {
    fetchMock.mockImplementation(async () =>
      mockJsonResponse(200, {
        lesson_id: "l1",
        base: { kind: "baseline", label: "Baseline" },
        target: { kind: "version", id: "v1", version_number: 1, label: "v1" },
        summary: { added_blocks: 1, removed_blocks: 1, modified_blocks: 1 },
        blocks: [
          {
            change_type: "added",
            base_text: null,
            target_text: "<script>alert('xss')</script> [click](javascript:alert(1))",
            segments: [],
          },
          {
            change_type: "removed",
            base_text: "Old sentence.",
            target_text: null,
            segments: [],
          },
          {
            change_type: "modified",
            base_text: "Before text",
            target_text: "After text",
            segments: [],
          },
        ],
        preference_snapshot: {},
        validation_status: "passed",
      })
    );

    const { container } = render(
      <DiffViewer
        lessonId="l1"
        hasBaseline={true}
        versions={[
          {
            id: "v1",
            lesson_id: "l1",
            version_number: 1,
            revision_count: 0,
            preference_snapshot: {},
            created_at: "2026-12-26T00:00:00Z",
          },
        ]}
        activeVersionId="v1"
      />
    );

    await waitFor(() => {
      expect(screen.getByText("+ Added")).toBeInTheDocument();
      expect(screen.getByText("− Removed")).toBeInTheDocument();
      expect(screen.getByText("~ Modified")).toBeInTheDocument();
    });
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText(/<script>alert/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /click/i })).not.toBeInTheDocument();
  });

  it("submits feedback and handles explicit Accept/Dismiss recommendation", async () => {
    let status: "pending_review" | "accepted" = "pending_review";
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/lessons/l1/feedback?limit=20")) {
        return mockJsonResponse(200, {
          items: [
            {
              id: "fb1",
              lesson_id: "l1",
              personalized_version_id: "v1",
              difficulty_rating: 5,
              clarity_rating: 2,
              usefulness_rating: 4,
              written_feedback: "Too hard",
              recommended_changes: {
                summary: "Switch level to beginner?",
                changes: { learning_level: "beginner" },
              },
              recommendation_status: status,
              recommendation_responded_at: null,
              created_at: "2026-12-26T00:00:00Z",
            },
          ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        });
      }
      if (url.endsWith("/feedback/fb1/recommendation/respond") && init?.method === "POST") {
        status = "accepted";
        return mockJsonResponse(200, {
          feedback_id: "fb1",
          recommendation_status: "accepted",
          updated_profile: null,
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r", details: [] },
      });
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <FeedbackPanel lessonId="l1" versionId="v1" />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/switch level to beginner/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^accept$/i }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/applied to your learning preferences/i);
    });
  });
});
