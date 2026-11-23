// SPDX-License-Identifier: AGPL-3.0-or-later
/** Plain-language job schedules. Crons are five fields in US/Eastern (the server's rule). */

export type Preset = "daily" | "weekdays" | "hourly" | "every15" | "every30" | "custom";

export const PRESETS: { id: Preset; label: string }[] = [
  { id: "daily", label: "Every day" },
  { id: "weekdays", label: "Weekdays" },
  { id: "hourly", label: "Every hour" },
  { id: "every30", label: "Every 30 minutes" },
  { id: "every15", label: "Every 15 minutes" },
  { id: "custom", label: "Custom (cron)" },
];

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const NUM = /^\d{1,2}$/;

/** "6:00 AM", from cron minute and hour fields. */
export function clock(minute: number, hour: number): string {
  const h = hour % 12 || 12;
  return `${h}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

/** "Daily at 6:00 AM ET", "Weekdays at 5:30 PM ET", "Every 15 minutes", or the raw cron. */
export function describeCron(cron: string | null | undefined): string {
  if (!cron) return "Only when you run it";
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return `Custom: ${cron}`;
  const [m = "", h = "", dom = "", mon = "", dow = ""] = parts;
  const everyDay = dom === "*" && mon === "*";
  const step = /^\*\/(\d+)$/.exec(m);
  if (step && h === "*" && everyDay && dow === "*")
    return step[1] === "1" ? "Every minute" : `Every ${step[1]} minutes`;
  if (NUM.test(m) && h === "*" && everyDay && dow === "*")
    return m === "0" ? "Every hour" : `Every hour at :${m.padStart(2, "0")}`;
  if (NUM.test(m) && NUM.test(h) && everyDay) {
    const at = `${clock(Number(m), Number(h))} ET`;
    if (dow === "*") return `Daily at ${at}`;
    if (dow === "1-5" || dow === "mon-fri") return `Weekdays at ${at}`;
    if (/^[0-6]$/.test(dow)) return `${DAYS[Number(dow)]}s at ${at}`;
  }
  return `Custom: ${cron}`;
}

/** Which editor preset a cron matches, with its time as "HH:MM" for a time input. */
export function toPreset(cron: string | null | undefined): { preset: Preset; time: string } {
  const parts = (cron ?? "").trim().split(/\s+/);
  const [m = "", h = "", dom = "", mon = "", dow = ""] = parts;
  const time = NUM.test(m) && NUM.test(h) ? `${h.padStart(2, "0")}:${m.padStart(2, "0")}` : "06:00";
  if (parts.length === 5 && dom === "*" && mon === "*") {
    if (NUM.test(m) && NUM.test(h) && dow === "*") return { preset: "daily", time };
    if (NUM.test(m) && NUM.test(h) && dow === "1-5") return { preset: "weekdays", time };
    if (m === "0" && h === "*" && dow === "*") return { preset: "hourly", time };
    if (m === "*/30" && h === "*" && dow === "*") return { preset: "every30", time };
    if (m === "*/15" && h === "*" && dow === "*") return { preset: "every15", time };
  }
  return { preset: "custom", time };
}

/** The cron for a preset ("custom" returns `custom` unchanged). */
export function fromPreset(preset: Preset, time: string, custom: string): string {
  const [hh = "6", mm = "0"] = time.split(":");
  const h = String(Number(hh));
  const m = String(Number(mm));
  switch (preset) {
    case "daily":
      return `${m} ${h} * * *`;
    case "weekdays":
      return `${m} ${h} * * 1-5`;
    case "hourly":
      return "0 * * * *";
    case "every30":
      return "*/30 * * * *";
    case "every15":
      return "*/15 * * * *";
    case "custom":
      return custom.trim();
  }
}
