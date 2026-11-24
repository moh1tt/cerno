// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Canvas libraries (Lightweight Charts, ECharts) parse colours themselves and may not know
 * `oklch()`. Resolve a token to `rgba(...)` by painting one pixel: the browser converts.
 */
let probe: CanvasRenderingContext2D | null | undefined;

function context(): CanvasRenderingContext2D | null {
  if (probe === undefined) {
    try {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      probe = canvas.getContext("2d", { willReadFrequently: true });
    } catch {
      probe = null; // no canvas (tests): callers get the colour unchanged
    }
  }
  return probe;
}

/** `color` (any CSS colour) as `rgba(r, g, b, a)`, its alpha multiplied by `alpha`. */
export function toRgba(color: string, alpha = 1): string {
  const ctx = context();
  if (!ctx || !color) return color;
  ctx.clearRect(0, 0, 1, 1);
  ctx.fillStyle = "#000";
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, 1, 1);
  const [r = 0, g = 0, b = 0, a = 255] = ctx.getImageData(0, 0, 1, 1).data;
  return `rgba(${r}, ${g}, ${b}, ${Math.round((a / 255) * alpha * 1000) / 1000})`;
}
