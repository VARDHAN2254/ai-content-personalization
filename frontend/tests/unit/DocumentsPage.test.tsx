import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../../src/app/App";
import { setCsrfToken } from "../../src/services/apiClient";

function mockJsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Phase 5 Mode B Documents UI & Deleted Source Badge", () => {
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

  it("uploads small TXT (201 ready) and handles delete with snapshot notice", async () => {
    let deleted = false;
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse(200, {
          user: {
            id: "u1",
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
        return mockJsonResponse(200, { csrf_token: "csrf_doc" });
      }
      if (url.endsWith("/documents") && init?.method === "POST") {
        return mockJsonResponse(201, {
          id: "d1",
          original_filename: "notes.txt",
          file_format: "txt",
          file_size_bytes: 120,
          page_count: null,
          section_count: 1,
          char_count: 120,
          status: "ready",
          error_code: null,
          created_at: "2026-12-26T00:00:00Z",
        });
      }
      if (url.includes("/documents?limit=20")) {
        return mockJsonResponse(200, {
          items: deleted
            ? []
            : [
                {
                  id: "d1",
                  original_filename: "notes.txt",
                  file_format: "txt",
                  file_size_bytes: 120,
                  page_count: null,
                  section_count: 1,
                  char_count: 120,
                  status: "ready",
                  error_code: null,
                  created_at: "2026-12-26T00:00:00Z",
                },
              ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        });
      }
      if (url.endsWith("/documents/d1") && init?.method === "DELETE") {
        deleted = true;
        return new Response(null, { status: 204 });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r", details: [] },
      });
    });

    const { container } = render(
      <MemoryRouter initialEntries={["/documents"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("notes.txt")).toBeInTheDocument();
    });

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["# Notes\n\nBody text"], "notes.txt", { type: "text/plain" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/is ready/i);
    });

    fireEvent.click(screen.getByRole("button", { name: /delete/i }));
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/baseline snapshot/i);
    });
  });

  it("displays Source document deleted badge and safe section citations on lesson detail", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse(200, {
          user: {
            id: "u1",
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
        return mockJsonResponse(200, { csrf_token: "csrf_cite" });
      }
      if (url.endsWith("/lessons/lb1")) {
        return mockJsonResponse(200, {
          id: "lb1",
          source_type: "document",
          title: "PDF Study Guide",
          workflow_status: "completed",
          current_version_number: 1,
          source_document_deleted: true,
          baseline_content: "# Base",
          latest_validation_summary: null,
          created_at: "2026-12-26T00:00:00Z",
          updated_at: "2026-12-26T00:00:00Z",
        });
      }
      if (url.includes("/lessons/lb1/versions?limit=20")) {
        return mockJsonResponse(200, {
          items: [
            {
              id: "v1",
              lesson_id: "lb1",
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
      if (url.endsWith("/lessons/lb1/versions/v1")) {
        return mockJsonResponse(200, {
          id: "v1",
          lesson_id: "lb1",
          version_number: 1,
          revision_count: 0,
          preference_snapshot: {},
          content_markdown: "# PDF Study Guide\n\nGrounded summary.",
          structured_sections: [
            { section_index: 0, heading: "Overview", source_section_indices: [0, 1] },
          ],
          validation_result: null,
          created_at: "2026-12-26T00:00:00Z",
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/lessons/lb1"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/source document deleted/i)).toBeInTheDocument();
      expect(screen.getByText(/overview: section\(s\) 0, 1/i)).toBeInTheDocument();
    });
  });
});
