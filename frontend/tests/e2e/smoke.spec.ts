import { expect, test } from "@playwright/test";

test("renders app shell cleanly with mocked backend and zero console errors", async ({ page }) => {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });

  // Mock backend health endpoint cleanly (no live backend required for smoke check).
  await page.route("**/api/v1/health/live", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "ok", timestamp: "2026-12-25T00:00:00Z" }),
    });
  });

  await page.goto("/");

  await expect(page.getByRole("navigation", { name: /primary navigation/i })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /multi-agent ai content personalization engine/i })
  ).toBeVisible();

  // Verify no session tokens are placed in browser storage.
  const localKeys = await page.evaluate(() => Object.keys(window.localStorage));
  expect(localKeys).toEqual([]);

  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
});
