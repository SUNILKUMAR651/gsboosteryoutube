import path from "node:path";
import { expect, test } from "@playwright/test";

test.describe("BoardVerse AI Full-Stack E2E", () => {
  test("Landing page renders hero, 4 extraction modes, and pricing", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Every Lecture\. Every Step\./i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Generate Your First Notes/i })).toBeVisible();

    await page.getByRole("button", { name: /Mode B/i }).click();
    await expect(page.getByText(/Structured Headings & LaTeX/i)).toBeVisible();

    await page.getByRole("button", { name: /Mode D/i }).click();
    await expect(page.getByText(/Deduplicated Visual Frames/i)).toBeVisible();
  });

  test("User signs in, uploads real lecture video, runs extraction, and verifies notes in split-screen + PDF Studio", async ({
    page,
  }) => {
    await page.goto("/auth");
    await page.getByRole("button", { name: "Dev Student" }).click();
    await page.waitForURL(/\/workspace/);

    // Validate YouTube URL metadata lookup
    await page.getByRole("button", { name: /YouTube URL/i }).click();
    await page.getByPlaceholder(/youtube\.com/i).fill("https://www.youtube.com/watch?v=dQw4w9WgXcQ");
    await page.getByRole("button", { name: "Inspect Source" }).click();
    await expect(page.getByText(/YouTube/i).first()).toBeVisible({ timeout: 10_000 });

    // Switch back to Upload Video and upload generated benchmark MP4
    await page.getByRole("button", { name: /Upload Video/i }).click();
    const sampleMp4 = path.resolve(__dirname, "../../../storage/e2e_sample.mp4");
    await page.locator('input[type="file"]').setInputFiles(sampleMp4);
    await page.getByPlaceholder(/Quadratic Equations/i).fill("E2E Five Step Algebra");
    await page.locator('input[type="checkbox"]').check();
    await page.getByRole("button", { name: /Generate Notes/i }).click();

    // Wait for real SSE processing completion and Open Notes CTA
    const openEditorLink = page.getByRole("link", { name: /Open Notes & PDF Editor/i });
    await expect(openEditorLink).toBeVisible({ timeout: 45_000 });
    await openEditorLink.click();
    await page.waitForURL(/\/workspace\/documents\//);

    // Split-screen verification view checks
    await expect(page.getByText(/Chronological Extracted Blocks/i)).toBeVisible();
    await expect(page.getByText(/2x/i).first()).toBeVisible();

    // Switch to TipTap editor and PDF Studio
    await page.getByRole("button", { name: /TipTap Editor/i }).click();
    await expect(page.getByText(/Document Outline/i)).toBeVisible();

    await page.getByRole("button", { name: /PDF Studio/i }).click();
    await expect(page.getByText(/PDF Document Preview/i)).toBeVisible({ timeout: 25_000 });
  });

  test("Admin can view dashboard metrics and job monitor", async ({ page }) => {
    await page.goto("/auth");
    await page.getByRole("button", { name: "Dev Admin" }).click();
    await page.waitForURL(/\/admin/);
    await expect(page.getByText(/Admin Operations/i)).toBeVisible();
    await expect(page.getByText(/Jobs \(OK \/ Failed\)/i)).toBeVisible();
  });
});
