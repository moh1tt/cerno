// SPDX-License-Identifier: AGPL-3.0-or-later
// WCAG 2.2 AA for the token pairs we actually use (docs/04-design-system.md §8).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

// Read from disk: Vitest stubs CSS imports (even `?raw`) to empty strings. Vitest runs
// with the package root as cwd.
const css = readFileSync(resolve(process.cwd(), "src/styles/tokens.css"), "utf8").replace(
  /\r\n/g,
  "\n",
);

type Rgb = [number, number, number]; // linear sRGB 0..1

function oklchToLinear(l: number, c: number, h: number): Rgb {
  const a = c * Math.cos((h * Math.PI) / 180);
  const b = c * Math.sin((h * Math.PI) / 180);
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const clamp = (x: number) => Math.min(1, Math.max(0, x));
  return [
    clamp(4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_),
    clamp(-1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_),
    clamp(-0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_),
  ];
}

function hexToLinear(hex: string): Rgb {
  const v = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  return v.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)) as Rgb;
}

function parseColor(value: string): Rgb {
  const ok = /^oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)$/.exec(value.trim());
  if (ok) return oklchToLinear(Number(ok[1]), Number(ok[2]), Number(ok[3]));
  if (/^#[0-9a-f]{6}$/i.test(value.trim())) return hexToLinear(value.trim());
  throw new Error(`unsupported colour ${value}`);
}

const luminance = ([r, g, b]: Rgb) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** Custom properties declared in the first block whose selector list starts with `selector`. */
function block(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  if (start < 0) throw new Error(`no block ${selector}`);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  return Object.fromEntries(
    [...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1] as string, m[2] as string]),
  );
}

const dark = block(':root,\n[data-theme="dark"]');
const light = block('[data-theme="light"] {');
const themes = { dark, light } as const;
const SURFACES = ["--bg-canvas", "--bg-surface", "--bg-elevated"] as const;

describe.each(Object.entries(themes))("%s theme contrast", (_, tokens) => {
  const color = (name: string) => parseColor(tokens[name] ?? "");

  it.each(["--text-primary", "--text-secondary", "--text-tertiary", "--up", "--down", "--accent"])(
    "%s is AA body text (4.5:1) on every surface",
    (fg) => {
      for (const bg of SURFACES) expect(contrast(color(fg), color(bg))).toBeGreaterThanOrEqual(4.5);
    },
  );

  it.each(["--warn", "--info"])("%s is AA on surfaces", (fg) => {
    for (const bg of SURFACES) expect(contrast(color(fg), color(bg))).toBeGreaterThanOrEqual(4.5);
  });

  it("up and down differ in luminance, not only hue (§2.1)", () => {
    const ratio = contrast(color("--up"), color("--down"));
    expect(ratio).toBeGreaterThan(1.1);
  });
});

describe("colour-blind palette", () => {
  const cbDark = block('[data-palette="cb"] {');
  const cbLight = block('[data-theme="light"][data-palette="cb"]');
  it.each([
    ["dark", cbDark, dark],
    ["light", cbLight, light],
  ])("%s up/down stay AA on surfaces", (_, cb, base) => {
    for (const fg of ["--up", "--down"]) {
      for (const bg of SURFACES) {
        expect(
          contrast(parseColor(cb[fg] ?? ""), parseColor(base[bg] ?? "")),
        ).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});

it("light theme defines every colour the dark theme does", () => {
  const colours = (t: Record<string, string>) =>
    Object.keys(t).filter((k) => !k.startsWith("--shadow"));
  expect(colours(light).sort()).toEqual(colours(dark).sort());
});
