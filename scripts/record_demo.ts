#!/usr/bin/env tsx
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Demo recording pipeline (P3-06, §2 "Demo assets pipeline").
 *
 * Records Playwright flows against the running Cerno server (demo data),
 * then encodes each clip to an optimised GIF via ffmpeg + gifski.
 *
 * Usage:
 *   npx tsx scripts/record_demo.ts
 *   CERNO_E2E_BASE_URL=http://localhost:3000 npx tsx scripts/record_demo.ts
 *
 * Requires:
 *   - Playwright (pnpm install in root)
 *   - ffmpeg in PATH
 *   - gifski in PATH (optional; falls back to ffmpeg palette GIF)
 *
 * Output:
 *   docs/assets/demo-hero.gif      (1440×900, 12–15 s, main hero)
 *   docs/assets/demo-graph.gif     (1440×900, 8 s, graph explorer)
 *   docs/assets/demo-screener.gif  (1440×900, 6 s, screener)
 *   docs/assets/demo-copilot.gif   (1440×900, 8 s, copilot)
 */

import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { chromium, type Page } from "playwright";

const BASE_URL = process.env.CERNO_E2E_BASE_URL ?? "http://localhost:3000";
const ASSETS_DIR = join(process.cwd(), "docs", "assets");
const TMP_DIR = join(process.cwd(), "tmp", "demo-frames");

function ensureDirs() {
  mkdirSync(ASSETS_DIR, { recursive: true });
  mkdirSync(TMP_DIR, { recursive: true });
}

function hasGifski(): boolean {
  return spawnSync("gifski", ["--version"], { stdio: "ignore" }).status === 0;
}

function hasFfmpeg(): boolean {
  return spawnSync("ffmpeg", ["-version"], { stdio: "ignore" }).status === 0;
}

async function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

/** Record a Playwright clip to a GIF. */
async function record(name: string, flow: (page: Page) => Promise<void>): Promise<void> {
  console.log(`\n▶ Recording: ${name}`);
  const videoDir = join(TMP_DIR, name);
  mkdirSync(videoDir, { recursive: true });

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    recordVideo: {
      dir: videoDir,
      size: { width: 1440, height: 900 },
    },
  });

  const page = await context.newPage();
  try {
    await flow(page);
    await sleep(500);
  } finally {
    await context.close();
    await browser.close();
  }

  // Find the recorded video
  const webmFiles = readdirSync(videoDir)
    .filter((f: string) => f.endsWith(".webm"))
    .map((f: string) => join(videoDir, f));

  if (!webmFiles.length) {
    console.warn(`  ⚠ No video recorded for ${name}`);
    return;
  }
  const webm = webmFiles[0]!;
  const gif = join(ASSETS_DIR, `demo-${name}.gif`);

  if (hasGifski()) {
    // High-quality: webm → PNG frames → gifski
    const framesDir = join(videoDir, "frames");
    mkdirSync(framesDir, { recursive: true });
    spawnSync("ffmpeg", ["-y", "-i", webm, "-vf", "fps=24", join(framesDir, "frame%04d.png")], {
      stdio: "inherit",
    });
    spawnSync(
      "gifski",
      [
        "--fps",
        "24",
        "--quality",
        "90",
        "-o",
        gif,
        ...readdirSync(framesDir).map((f: string) => join(framesDir, f)),
      ],
      { stdio: "inherit" },
    );
  } else if (hasFfmpeg()) {
    // Fallback: palette GIF via ffmpeg
    const palette = join(videoDir, "palette.png");
    spawnSync(
      "ffmpeg",
      ["-y", "-i", webm, "-vf", "fps=15,scale=1440:-1:flags=lanczos,palettegen", palette],
      { stdio: "inherit" },
    );
    spawnSync(
      "ffmpeg",
      [
        "-y",
        "-i",
        webm,
        "-i",
        palette,
        "-lavfi",
        "fps=15,scale=1440:-1:flags=lanczos[x];[x][1:v]paletteuse",
        gif,
      ],
      { stdio: "inherit" },
    );
  } else {
    console.warn("  ⚠ Neither gifski nor ffmpeg found; skipping GIF encoding.");
    return;
  }

  const statResult = spawnSync("stat", ["-c%s", gif], { encoding: "utf8" });
  const statFallback = spawnSync("stat", ["-f%z", gif], { encoding: "utf8" });
  const sizeStr = (statResult.stdout || statFallback.stdout || "0").trim();
  const sizeKb = Math.round(parseInt(sizeStr) / 1024);
  console.log(`  ✓ ${gif} (${sizeKb} KB)`);
}

// ---------------------------------------------------------------------------
// Flow definitions
// ---------------------------------------------------------------------------

async function heroFlow(page: Page) {
  await page.goto(BASE_URL);
  await page.waitForLoadState("networkidle");
  await sleep(1000);

  // ⌘K → search NVDA
  await page.keyboard.press("Meta+k");
  await sleep(300);
  await page.keyboard.type("NVDA");
  await sleep(500);
  await page.keyboard.press("Enter");
  await page.waitForLoadState("networkidle");
  await sleep(1500);

  // Click the chart tab
  const chartTab = page.locator('[data-tab="chart"], [aria-label*="Chart"]').first();
  if (await chartTab.isVisible()) {
    await chartTab.click();
    await sleep(1200);
  }

  // Click the factors tab
  const factorsTab = page.locator('[data-tab="factors"], [aria-label*="Factor"]').first();
  if (await factorsTab.isVisible()) {
    await factorsTab.click();
    await sleep(1200);
  }

  // Click the graph tab
  const graphTab = page.locator('[data-tab="graph"], [aria-label*="Graph"]').first();
  if (await graphTab.isVisible()) {
    await graphTab.click();
    await sleep(2000);
  }
}

async function graphFlow(page: Page) {
  await page.goto(`${BASE_URL}/graph`);
  await page.waitForLoadState("networkidle");
  await sleep(1500);

  // Search for NVDA in the graph
  const searchInput = page
    .locator('input[placeholder*="search"], input[placeholder*="Search"]')
    .first();
  if (await searchInput.isVisible()) {
    await searchInput.fill("NVDA");
    await sleep(300);
    await searchInput.press("Enter");
    await sleep(2000);
  }

  // Pan/zoom the graph a bit
  await page.mouse.move(720, 450);
  await sleep(500);
  await page.mouse.wheel(0, -200);
  await sleep(800);
  await page.mouse.wheel(0, 100);
  await sleep(500);
}

async function screenerFlow(page: Page) {
  await page.goto(`${BASE_URL}/screener`);
  await page.waitForLoadState("networkidle");
  await sleep(1200);

  // Type a query
  const queryInput = page
    .locator('input[placeholder*="filter"], textarea[placeholder*="filter"]')
    .first();
  if (await queryInput.isVisible()) {
    await queryInput.fill("quality_pct > 70");
    await queryInput.press("Enter");
    await sleep(1500);
  }
}

async function copilotFlow(page: Page) {
  await page.goto(BASE_URL);
  await page.waitForLoadState("networkidle");
  await sleep(800);

  // Open copilot drawer
  await page.keyboard.press("Meta+j");
  await sleep(600);

  // Type a question (the demo CapabilityGate will show if no LLM — that's fine)
  const input = page.locator('textarea[placeholder*="Ask"]').first();
  if (await input.isVisible()) {
    await input.fill("Compare NVDA vs AMD on quality and valuation");
    await sleep(500);
  }
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

async function main() {
  ensureDirs();

  if (!hasFfmpeg()) {
    console.warn(
      "⚠ ffmpeg not found — GIF encoding will be skipped. Install ffmpeg to produce assets.",
    );
  }

  await record("hero", heroFlow);
  await record("graph", graphFlow);
  await record("screener", screenerFlow);
  await record("copilot", copilotFlow);

  console.log("\n✓ All flows recorded. Assets in docs/assets/");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
