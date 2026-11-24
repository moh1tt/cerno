// SPDX-License-Identifier: AGPL-3.0-or-later
/** Volume profile overlay (EQ-11): horizontal bars at the right of the price pane, one per
 * price bin from the server (`vp:n`), split into up and down volume; the point of control
 * (largest bin) is outlined. A Lightweight Charts series primitive. */
import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";

export interface ProfileBin {
  low: number;
  high: number;
  volume: number;
  up_volume: number;
}

export interface ProfileColors {
  up: string;
  down: string;
  outline: string;
}

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

/** Widest bar as a share of the pane width. */
const WIDTH = 0.18;

class Renderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly source: VolumeProfile,
    private readonly series: ISeriesApi<SeriesType> | null,
  ) {}

  draw(target: Target): void {
    const { bins, colors } = this.source;
    const series = this.series;
    if (!series || bins.length === 0) return;
    const max = Math.max(...bins.map((b) => b.volume));
    if (max <= 0) return;
    const poc = bins.findIndex((b) => b.volume === max);
    target.useBitmapCoordinateSpace(
      ({ context: ctx, bitmapSize, horizontalPixelRatio: hr, verticalPixelRatio: vr }) => {
        const right = bitmapSize.width;
        const full = bitmapSize.width * WIDTH;
        bins.forEach((b, i) => {
          const top = series.priceToCoordinate(b.high);
          const bottom = series.priceToCoordinate(b.low);
          if (top == null || bottom == null) return;
          const y = Math.round(top * vr) + 1;
          const h = Math.max(1, Math.round((bottom - top) * vr) - 2);
          const w = (b.volume / max) * full;
          const upW = b.volume > 0 ? (b.up_volume / b.volume) * w : 0;
          ctx.fillStyle = colors.up;
          ctx.fillRect(right - w, y, upW, h);
          ctx.fillStyle = colors.down;
          ctx.fillRect(right - w + upW, y, w - upW, h);
          if (i === poc) {
            ctx.strokeStyle = colors.outline;
            ctx.lineWidth = Math.max(1, hr);
            ctx.strokeRect(right - w + 0.5, y + 0.5, w - 1, h - 1);
          }
        });
      },
    );
  }
}

class View implements IPrimitivePaneView {
  constructor(private readonly source: VolumeProfile) {}

  zOrder() {
    return "bottom" as const;
  }

  renderer(): IPrimitivePaneRenderer {
    return new Renderer(this.source, this.source.series);
  }
}

export class VolumeProfile implements ISeriesPrimitive<Time> {
  bins: ProfileBin[] = [];
  colors: ProfileColors = { up: "transparent", down: "transparent", outline: "transparent" };
  series: ISeriesApi<SeriesType> | null = null;
  private request: (() => void) | null = null;
  private readonly views = [new View(this)];

  attached({ series, requestUpdate }: SeriesAttachedParameter<Time>): void {
    this.series = series;
    this.request = requestUpdate;
  }

  detached(): void {
    this.series = null;
    this.request = null;
  }

  update(bins: ProfileBin[], colors: ProfileColors): void {
    this.bins = bins;
    this.colors = colors;
    this.request?.();
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }
}
