// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, test } from "@playwright/test";

const SECTIONS = [
  ["/markets", "Markets"],
  ["/sectors", "Sector rotation"],
  ["/screener", "Screener"],
  ["/watchlists", "Watchlists"],
  ["/portfolio", "Portfolio"],
  ["/graph", "Graph Explorer"],
  ["/research", "Research"],
  ["/alerts", "Alerts"],
  ["/t/NVDA", "NVDA"],
  ["/settings/providers", "Providers"],
  ["/settings/data-health", "Data health"],
  ["/settings/jobs", "Jobs"],
  ["/settings/appearance", "Appearance"],
  ["/settings/notifications", "Notifications"],
  ["/settings/plugins", "Plugins"],
  ["/settings/about", "About"],
] as const;

// Smoke tests start past first run; against a real server a fresh data dir would otherwise
// send Home to the welcome screen. The welcome flow has its own test below.
test.beforeEach(async ({ page }) => {
  await page.route("**/api/v1/onboarding", (route) =>
    route.request().method() === "GET"
      ? route.fulfill({
          json: {
            data: {
              status: "demo",
              preset: null,
              starter_lists: [],
              tickers: [],
              available_lists: [],
            },
            meta: {},
          },
        })
      : route.fallback(),
  );
});

test("home page renders inside the shell", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Cerno" })).toBeAttached();
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await expect(page.getByRole("contentinfo", { name: "System status" })).toBeVisible();
});

for (const [path, heading] of SECTIONS) {
  test(`${path} renders`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("sidebar, g-chords and the command palette navigate", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Screener" })
    .click();
  await expect(page).toHaveURL(/\/screener$/);

  await page.locator("body").press("g");
  await page.locator("body").press("p");
  await expect(page).toHaveURL(/\/portfolio$/);

  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Search tickers, screens, commands…").fill("aapl");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/t\/AAPL$/);
  await expect(page.getByRole("heading", { name: "AAPL", level: 1 })).toBeVisible();
});

test("theme setting persists across reloads", async ({ page }) => {
  await page.goto("/settings/appearance");
  await page.getByRole("radio", { name: /Light/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("unknown routes show a not-found page", async ({ page }) => {
  await page.goto("/definitely-not-a-page");
  await expect(page.getByText("Nothing here")).toBeVisible();
});

test("welcome screen opens the setup wizard", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/welcome");
  await expect(
    page.getByRole("heading", { name: /Your research terminal/, level: 1 }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Connect data" }).click();
  await expect(page).toHaveURL(/\/setup\?step=preset$/);
  await expect(page.getByRole("heading", { name: "Choose a preset", level: 1 })).toBeVisible();
  await page.getByRole("radio", { name: /Zero keys/ }).check({ force: true });
  await page.getByRole("button", { name: "Continue with Zero keys" }).click();
  await expect(page.getByRole("heading", { name: "Add keys", level: 1 })).toBeVisible();
  expect(errors).toEqual([]);
});
