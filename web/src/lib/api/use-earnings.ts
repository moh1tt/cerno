// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type EarningsCalendar = Schemas["EarningsCalendarOut"];
export type EarningsEventOut = Schemas["EarningsEventOut"];

/** Earnings events in [start, end] optionally filtered to a symbol list. */
export function useEarningsCalendar(start: string, end: string, symbols: string[]) {
  return useQuery({
    queryKey: ["earnings-calendar", start, end, symbols.join(",")],
    queryFn: async (): Promise<EarningsCalendar> => {
      const { data, error } = await api.GET("/api/v1/calendar/earnings", {
        params: {
          query: {
            start,
            end,
            symbols: symbols.length ? symbols.join(",") : null,
          },
        },
      });
      if (error || !data) throw new Error("earnings calendar request failed");
      return data.data;
    },
    staleTime: 60 * 60_000, // 1 h — calendar changes rarely
    retry: 1,
  });
}
