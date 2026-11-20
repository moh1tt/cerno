// SPDX-License-Identifier: AGPL-3.0-or-later
import type { MarketState } from "@cerno/ui";

/** US equity session state in New York time. Holidays are not modelled yet (MD-24). */
export function marketState(now: Date): MarketState {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  if (get("weekday") === "Sat" || get("weekday") === "Sun") return "closed";
  const minutes = Number(get("hour")) * 60 + Number(get("minute"));
  if (minutes >= 4 * 60 && minutes < 9 * 60 + 30) return "pre";
  if (minutes >= 9 * 60 + 30 && minutes < 16 * 60) return "open";
  if (minutes >= 16 * 60 && minutes < 20 * 60) return "post";
  return "closed";
}
