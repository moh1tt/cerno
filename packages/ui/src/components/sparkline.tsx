// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef } from "react";

import { cn } from "../lib/cn";
import { direction, formatNumber } from "../lib/format";
import { cssVar, useThemeVersion } from "../lib/use-theme-version";

export interface SparklineProps {
  values: readonly number[];
  /** Reference level (usually the open or previous close); colours the line up/down. */
  baseline?: number;
  width?: number;
  height?: number;
  className?: string;
  /** Accessible description; defaults to "first → last". */
  label?: string;
}

interface Geometry {
  points: [number, number][];
  baselineY: number | null;
}

/** Map values to canvas coordinates with 1px padding. Exported for tests. */
export function sparklineGeometry(
  values: readonly number[],
  width: number,
  height: number,
  baseline?: number,
): Geometry {
  const pad = 1;
  const all = baseline === undefined ? values : [...values, baseline];
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const span = hi - lo || 1;
  const y = (v: number) => pad + (height - 2 * pad) * (1 - (v - lo) / span);
  const step = values.length > 1 ? (width - 2 * pad) / (values.length - 1) : 0;
  return {
    points: values.map((v, i) => [pad + i * step, y(v)]),
    baselineY: baseline === undefined ? null : y(baseline),
  };
}

/** 60×20 canvas line with a 10% area fill down to the baseline (§3). */
export function Sparkline({
  values,
  baseline,
  width = 60,
  height = 20,
  className,
  label,
}: SparklineProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  const themeVersion = useThemeVersion();
  const first = values[0];
  const last = values[values.length - 1];
  const dir = direction(last === undefined ? 0 : last - (baseline ?? first ?? last));

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx || values.length < 2) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const color = cssVar(
      canvas,
      dir === "down" ? "--down" : dir === "up" ? "--up" : "--text-tertiary",
    );
    const { points, baselineY } = sparklineGeometry(values, width, height, baseline);
    const floor = baselineY ?? height;

    ctx.beginPath();
    points.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.25;
    ctx.lineJoin = "round";
    ctx.stroke();

    const firstPoint = points[0];
    const lastPoint = points[points.length - 1];
    if (firstPoint && lastPoint) {
      ctx.lineTo(lastPoint[0], floor);
      ctx.lineTo(firstPoint[0], floor);
      ctx.closePath();
      ctx.globalAlpha = 0.1;
      ctx.fillStyle = color;
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    if (baselineY !== null) {
      ctx.beginPath();
      ctx.setLineDash([2, 2]);
      ctx.moveTo(0, baselineY);
      ctx.lineTo(width, baselineY);
      ctx.strokeStyle = cssVar(canvas, "--border-strong");
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }, [values, baseline, width, height, dir, themeVersion]);

  const description =
    label ??
    (first !== undefined && last !== undefined
      ? `Trend ${dir === "flat" ? "flat" : dir}, ${formatNumber(first)} to ${formatNumber(last)}`
      : "No data");
  return (
    <canvas
      ref={ref}
      role="img"
      aria-label={description}
      data-direction={dir}
      style={{ width, height }}
      className={cn("inline-block align-middle", className)}
    />
  );
}
