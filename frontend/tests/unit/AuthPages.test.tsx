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

describe("Phase 3 Auth & Profile UI", () => {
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

  it("shows account_link_required banner from OIDC callback redirect", () => {
    render(
      <MemoryRouter initialEntries={["/login?error=account_link_required"]}>
        <App />
      </MemoryRouter>
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/already exists/i);
    expect(screen.getByRole("link", { name: /continue with google/i })).toHaveAttribute(
      "href",
      expect.stringContaining("/auth/google/start?intent=login")
    );
  });

  it("completes Email OTP two-step login with CSRF header and zero localStorage", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/csrf")) {
        return mockJsonResponse(200, { csrf_token: "csrf_test_token_1" });
      }
      if (url.endsWith("/auth/otp/request")) {
        return mockJsonResponse(202, {
          message: "If eligible, a verification code has been sent.",
        });
      }
      if (url.endsWith("/auth/otp/verify")) {
        return mockJsonResponse(200, {
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "learner@example.com",
            display_name: "Ada",
            role: "learner",
            status: "active",
            email_verified: true,
            created_at: "2026-12-25T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        });
      }
      if (url.endsWith("/dashboard")) {
        return mockJsonResponse(200, {
          profile: {
            display_name: "Ada",
            learning_level: "beginner",
            explanation_style: "step_by_step",
            preferred_language: "en",
            content_length: "medium",
            learning_objectives: [],
            onboarding_completed: false,
            updated_at: "2026-12-25T00:00:00Z",
          },
          stats: { lessons_total: 2, documents_total: 1, pending_recommendations: 0 },
          recent_lessons: [],
          recent_documents: [],
          pending_recommendations: [],
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r1", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <App />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "learner@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send verification code/i }));

    await waitFor(() => {
      expect(screen.getByLabelText(/6-digit verification code/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/6-digit verification code/i), {
      target: { value: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: /verify and sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /welcome, ada/i })).toBeInTheDocument();
    });

    // Verify CSRF header attached on OTP verify request and no localStorage usage.
    const verifyCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/auth/otp/verify"));
    expect(verifyCall).toBeDefined();
    const init = verifyCall?.[1];
    expect(init?.credentials).toBe("include");
    expect((init?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf_test_token_1");
    expect(window.localStorage.length).toBe(0);
  });

  it("redirects unauthenticated users away from protected /profile to /login", async () => {
    fetchMock.mockImplementation(async (input) => {
      if (String(input).endsWith("/auth/me")) {
        return mockJsonResponse(401, {
          error: {
            code: "UNAUTHENTICATED",
            message: "Authentication required.",
            request_id: "r2",
            details: [],
          },
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r2", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/profile"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument();
    });
  });

  it("saves learner preferences on /profile with CSRF token", async () => {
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
            created_at: "2026-12-25T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        });
      }
      if (url.endsWith("/auth/csrf")) {
        return mockJsonResponse(200, { csrf_token: "csrf_sess_1" });
      }
      if (url.endsWith("/profile") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse(200, {
          display_name: "Ada",
          learning_level: "beginner",
          explanation_style: "step_by_step",
          preferred_language: "en",
          content_length: "medium",
          learning_objectives: ["Learn recursion"],
          onboarding_completed: true,
          updated_at: "2026-12-25T00:00:00Z",
        });
      }
      if (url.endsWith("/profile") && init?.method === "PUT") {
        return mockJsonResponse(200, {
          display_name: "Ada Lovelace",
          learning_level: "advanced",
          explanation_style: "concise",
          preferred_language: "en",
          content_length: "short",
          learning_objectives: ["Master dynamic programming"],
          onboarding_completed: true,
          updated_at: "2026-12-25T00:05:00Z",
        });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r3", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/profile"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByLabelText(/display name/i)).toHaveValue("Ada");
    });

    fireEvent.change(screen.getByLabelText(/display name/i), {
      target: { value: "Ada Lovelace" },
    });
    fireEvent.change(screen.getByLabelText(/learning level/i), {
      target: { value: "advanced" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save preferences/i }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/saved/i);
    });
    const putCall = fetchMock.mock.calls.find(
      ([url, init]) => String(url).endsWith("/profile") && init?.method === "PUT"
    );
    expect((putCall?.[1]?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf_sess_1");
  });

  it("lists sessions and revokes other sessions via non-secret handle", async () => {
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
            created_at: "2026-12-25T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        });
      }
      if (url.endsWith("/auth/csrf")) {
        return mockJsonResponse(200, { csrf_token: "csrf_sess_2" });
      }
      if (url.includes("/auth/sessions?limit=50")) {
        return mockJsonResponse(200, {
          items: [
            {
              session_handle_id: "11111111-1111-1111-1111-111111111111",
              is_current: true,
              user_agent_summary: "Mozilla/5.0 Test",
              created_at: "2026-12-25T00:00:00Z",
              last_seen_at: "2026-12-25T00:00:00Z",
              idle_expires_at: "2026-12-26T00:00:00Z",
              absolute_expires_at: "2027-01-01T00:00:00Z",
            },
          ],
          next_cursor: null,
          has_more: false,
          limit: 50,
        });
      }
      if (url.endsWith("/auth/sessions/revoke-all") && init?.method === "POST") {
        return mockJsonResponse(200, { revoked_count: 2 });
      }
      return mockJsonResponse(404, {
        error: { code: "NOT_FOUND", message: "Not found", request_id: "r4", details: [] },
      });
    });

    render(
      <MemoryRouter initialEntries={["/sessions"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("11111111-1111-1111-1111-111111111111")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /revoke other sessions/i }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(/revoked 2 other session/i);
    });
  });
});
