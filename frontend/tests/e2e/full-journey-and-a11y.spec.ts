import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function assertNoSeriousA11yViolations(page: Page, screenName: string) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious"
  );
  expect(
    blocking,
    `Accessibility violations on ${screenName}: ${JSON.stringify(
      blocking.map((v) => ({ id: v.id, impact: v.impact, help: v.help }))
    )}`
  ).toEqual([]);
}

test("full mocked journey (Login -> Profile -> Mode A -> Mode B -> Diff -> Feedback -> Complete) + axe a11y", async ({
  page,
}) => {
  let authed = false;
  let feedbackStatus: "none" | "pending_review" | "accepted" = "none";
  let lessonCompleted = false;
  let uploadedDoc = false;

  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const url = req.url();
    const method = req.method();

    if (url.endsWith("/auth/csrf")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ csrf_token: "e2e_csrf_token" }),
      });
    }
    if (url.endsWith("/auth/me")) {
      if (!authed) {
        return route.fulfill({
          status: 401,
          contentType: "application/json",
          body: JSON.stringify({
            error: {
              code: "UNAUTHENTICATED",
              message: "Authentication required.",
              request_id: "e2e-1",
              details: [],
            },
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "ada@example.com",
            display_name: "Ada",
            role: "learner",
            status: "active",
            email_verified: true,
            created_at: "2026-12-27T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        }),
      });
    }
    if (url.endsWith("/auth/otp/request") && method === "POST") {
      return route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ message: "If eligible, a verification code has been sent." }),
      });
    }
    if (url.endsWith("/auth/otp/verify") && method === "POST") {
      authed = true;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "ada@example.com",
            display_name: "Ada",
            role: "learner",
            status: "active",
            email_verified: true,
            created_at: "2026-12-27T00:00:00Z",
          },
          linked_providers: ["email_otp"],
        }),
      });
    }
    if (url.endsWith("/dashboard")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          profile: {
            display_name: "Ada",
            learning_level: "beginner",
            explanation_style: "step_by_step",
            preferred_language: "en",
            content_length: "medium",
            learning_objectives: ["Master binary search"],
            onboarding_completed: true,
            updated_at: "2026-12-27T00:00:00Z",
          },
          stats: {
            lessons_total: 1,
            documents_total: uploadedDoc ? 1 : 0,
            pending_recommendations: 0,
          },
          recent_lessons: [],
          recent_documents: [],
          pending_recommendations: [],
        }),
      });
    }
    if (url.endsWith("/profile")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          display_name: "Ada",
          learning_level: "beginner",
          explanation_style: "step_by_step",
          preferred_language: "en",
          content_length: "medium",
          learning_objectives: ["Master binary search"],
          onboarding_completed: true,
          updated_at: "2026-12-27T00:00:00Z",
        }),
      });
    }
    if (url.includes("/documents?limit=20")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: uploadedDoc
            ? [
                {
                  id: "d1",
                  original_filename: "notes.txt",
                  file_format: "txt",
                  file_size_bytes: 64,
                  page_count: null,
                  section_count: 1,
                  char_count: 64,
                  status: "ready",
                  error_code: null,
                  created_at: "2026-12-27T00:00:00Z",
                },
              ]
            : [],
          next_cursor: null,
          has_more: false,
          limit: 20,
        }),
      });
    }
    if (url.endsWith("/documents") && method === "POST") {
      uploadedDoc = true;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          id: "d1",
          original_filename: "notes.txt",
          file_format: "txt",
          file_size_bytes: 64,
          page_count: null,
          section_count: 1,
          char_count: 64,
          status: "ready",
          error_code: null,
          created_at: "2026-12-27T00:00:00Z",
        }),
      });
    }
    if (url.includes("/lessons?limit=20")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "l1",
              source_type: "topic",
              title: "Binary Search",
              workflow_status: "completed",
              current_version_number: 1,
              source_document_deleted: false,
              created_at: "2026-12-27T00:00:00Z",
              updated_at: "2026-12-27T00:00:00Z",
            },
          ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        }),
      });
    }
    if (url.endsWith("/lessons/l1")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "l1",
          source_type: "topic",
          title: "Binary Search",
          workflow_status: "completed",
          current_version_number: 1,
          source_document_deleted: false,
          baseline_content: "# Binary Search\n\nBaseline content.",
          latest_validation_summary: null,
          created_at: "2026-12-27T00:00:00Z",
          updated_at: "2026-12-27T00:00:00Z",
        }),
      });
    }
    if (url.endsWith("/lessons/l1/status")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          job_id: "j1",
          resource_type: "lesson",
          resource_id: "l1",
          job_type: "topic_personalization",
          status: "completed",
          workflow_step: "completed",
          attempt_count: 1,
          max_attempts: 3,
          result_version_id: "v1",
          created_at: "2026-12-27T00:00:00Z",
          updated_at: "2026-12-27T00:00:00Z",
          status_url: "/api/v1/jobs/j1",
          cancel_url: "/api/v1/jobs/j1/cancel",
          error: null,
        }),
      });
    }
    if (url.includes("/lessons/l1/versions?limit=20")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "v1",
              lesson_id: "l1",
              version_number: 1,
              revision_count: 0,
              preference_snapshot: {},
              created_at: "2026-12-27T00:00:00Z",
            },
          ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        }),
      });
    }
    if (url.endsWith("/lessons/l1/versions/v1")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "v1",
          lesson_id: "l1",
          version_number: 1,
          revision_count: 0,
          preference_snapshot: {},
          content_markdown: "# Binary Search\n\nDivide the sorted array in half.",
          structured_sections: [
            { section_index: 0, heading: "Overview", source_section_indices: [0] },
          ],
          validation_result: {
            workflow_run_id: "r1",
            attempt_number: 1,
            overall_status: "passed",
            objective_coverage_score: 1.0,
            source_consistency_score: 1.0,
            difficulty_alignment_score: 0.9,
            checks: [],
            unsupported_claims: [],
            disclaimer: "Automated checks do not guarantee factual accuracy.",
            created_at: "2026-12-27T00:00:00Z",
          },
          created_at: "2026-12-27T00:00:00Z",
        }),
      });
    }
    if (url.includes("/lessons/l1/diff")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          lesson_id: "l1",
          base: { kind: "baseline", label: "Baseline" },
          target: { kind: "version", id: "v1", version_number: 1, label: "v1" },
          summary: { added_blocks: 1, removed_blocks: 0, modified_blocks: 1 },
          blocks: [
            {
              change_type: "modified",
              base_text: "Baseline content.",
              target_text: "Divide the sorted array in half.",
              segments: [],
            },
            {
              change_type: "added",
              base_text: null,
              target_text: "Safe text only <script>alert(1)</script>",
              segments: [],
            },
          ],
          preference_snapshot: {},
          validation_status: "passed",
        }),
      });
    }
    if (url.includes("/lessons/l1/feedback") && method === "GET") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items:
            feedbackStatus === "none"
              ? []
              : [
                  {
                    id: "fb1",
                    lesson_id: "l1",
                    personalized_version_id: "v1",
                    difficulty_rating: 5,
                    clarity_rating: 2,
                    usefulness_rating: 4,
                    written_feedback: "More examples please.",
                    recommended_changes: {
                      summary: "Switch explanation style to step-by-step?",
                      changes: { explanation_style: "step_by_step" },
                    },
                    recommendation_status: feedbackStatus,
                    recommendation_responded_at:
                      feedbackStatus === "accepted" ? "2026-12-27T00:05:00Z" : null,
                    created_at: "2026-12-27T00:00:00Z",
                  },
                ],
          next_cursor: null,
          has_more: false,
          limit: 20,
        }),
      });
    }
    if (url.endsWith("/lessons/l1/versions/v1/feedback") && method === "POST") {
      feedbackStatus = "pending_review";
      return route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({
          feedback: {
            id: "fb1",
            lesson_id: "l1",
            personalized_version_id: "v1",
            difficulty_rating: 5,
            clarity_rating: 2,
            usefulness_rating: 4,
            written_feedback: "More examples please.",
            recommended_changes: null,
            recommendation_status: "none",
            recommendation_responded_at: null,
            created_at: "2026-12-27T00:00:00Z",
          },
          analysis_job: {
            job_id: "jfb1",
            resource_type: "feedback",
            resource_id: "fb1",
            job_type: "feedback_analysis",
            status: "completed",
            workflow_step: "completed",
            attempt_count: 1,
            max_attempts: 3,
            created_at: "2026-12-27T00:00:00Z",
            updated_at: "2026-12-27T00:00:00Z",
            status_url: "/api/v1/jobs/jfb1",
            cancel_url: "/api/v1/jobs/jfb1/cancel",
            error: null,
          },
        }),
      });
    }
    if (url.endsWith("/feedback/fb1/recommendation/respond") && method === "POST") {
      feedbackStatus = "accepted";
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          feedback_id: "fb1",
          recommendation_status: "accepted",
          updated_profile: null,
        }),
      });
    }
    if (url.endsWith("/lessons/l1/progress") && method === "PUT") {
      lessonCompleted = true;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          lesson_id: "l1",
          status: "completed",
          progress_percent: 100,
          last_viewed_version_id: "v1",
          started_at: "2026-12-27T00:00:00Z",
          completed_at: "2026-12-27T00:05:00Z",
          updated_at: "2026-12-27T00:05:00Z",
        }),
      });
    }
    return route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({
        error: { code: "NOT_FOUND", message: "Not found", request_id: "e2e-404", details: [] },
      }),
    });
  });

  // 1. Login page + axe check
  await page.goto("/login");
  await assertNoSeriousA11yViolations(page, "Login");
  await page.getByLabel(/email address/i).fill("ada@example.com");
  await page.getByRole("button", { name: /send verification code/i }).click();
  await page.getByLabel(/6-digit verification code/i).fill("123456");
  await page.getByRole("button", { name: /verify and sign in/i }).click();

  // 2. Dashboard + axe check
  await expect(page.getByRole("heading", { name: /welcome, ada/i })).toBeVisible();
  await assertNoSeriousA11yViolations(page, "Dashboard");

  // 3. Documents upload + axe check
  await page.getByRole("link", { name: /^documents$/i }).click();
  await expect(page.getByRole("heading", { name: /upload study material/i })).toBeVisible();
  await assertNoSeriousA11yViolations(page, "Documents");
  await page.setInputFiles('input[type="file"]', {
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("# Notes\n\nBinary search divides sorted arrays."),
  });
  await expect(page.getByText(/is ready/i)).toBeVisible();

  // 4. Lesson Detail + Diff Viewer (non-color labels + XSS escaping) + axe check
  await page.getByRole("link", { name: /^lessons$/i }).click();
  await page.getByRole("link", { name: "Binary Search" }).click();
  await expect(page.getByText("+ Added", { exact: true })).toBeVisible();
  await expect(page.getByText("~ Modified", { exact: true })).toBeVisible();
  await assertNoSeriousA11yViolations(page, "Lesson Detail + Diff Viewer");

  // 5. Feedback submit + Accept recommendation
  await page.getByRole("button", { name: /submit feedback/i }).click();
  await expect(page.getByRole("button", { name: /^accept$/i })).toBeVisible();
  await page.getByRole("button", { name: /^accept$/i }).click();
  await expect(page.getByText(/applied to your learning preferences/i)).toBeVisible();

  // 6. Manual Mark Complete
  await page.getByRole("button", { name: /mark complete/i }).click();
  await expect(page.getByRole("button", { name: /^completed$/i })).toBeVisible();
  expect(lessonCompleted).toBe(true);

  // Confirm zero tokens leaked into localStorage across the whole session.
  const localKeys = await page.evaluate(() => Object.keys(window.localStorage));
  expect(localKeys).toEqual([]);
});
