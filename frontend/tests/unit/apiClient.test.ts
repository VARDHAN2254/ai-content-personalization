import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, setCsrfToken } from "../../src/services/apiClient";

afterEach(() => {
  setCsrfToken(null);
  vi.restoreAllMocks();
});

describe("apiClient", () => {
  it("sends credentials include and X-CSRF-Token on mutating requests without localStorage", async () => {
    setCsrfToken("csrf-test-token");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    await apiRequest<{ ok: boolean }>("/profile", {
      method: "PUT",
      body: { learning_level: "beginner" },
      idempotencyKey: "idem-1",
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/profile"),
      expect.objectContaining({
        method: "PUT",
        credentials: "include",
        headers: expect.objectContaining({
          "Content-Type": "application/json",
          "X-CSRF-Token": "csrf-test-token",
          "Idempotency-Key": "idem-1",
        }),
      })
    );
    expect(localStorage.length).toBe(0);
  });

  it("parses canonical error envelope into ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "CSRF_INVALID",
            message: "Invalid CSRF token.",
            request_id: "req_abc",
            details: [],
          },
        }),
        { status: 403, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(apiRequest("/auth/logout", { method: "POST" })).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      code: "CSRF_INVALID",
      requestId: "req_abc",
    } satisfies Partial<ApiError>);
  });
});
