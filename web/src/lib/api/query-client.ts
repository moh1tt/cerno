// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient } from "@tanstack/react-query";

/**
 * The app's QueryClient.
 *
 * The API is the local Cerno server, so the browser's online/offline flag says nothing about
 * whether it is reachable. The default networkMode ("online") pauses every request while the
 * browser reports offline (after a VPN or Wi-Fi change), which left provider "Test" stuck on
 * "Testing…" with no request sent.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { refetchOnWindowFocus: false, networkMode: "always" },
      mutations: { networkMode: "always" },
    },
  });
}
