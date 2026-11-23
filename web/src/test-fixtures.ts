// SPDX-License-Identifier: AGPL-3.0-or-later
/** Shared API fixtures for tests. */
import type { ProviderInfo } from "./lib/api/use-providers";

/** A provider as `GET /api/v1/providers` returns it; override any field. */
export function provider(id: string, over: Partial<ProviderInfo> = {}): ProviderInfo {
  return {
    id,
    display_name: id[0]?.toUpperCase() + id.slice(1),
    homepage: "https://example.com",
    signup_url: `https://example.com/${id}/signup`,
    terms_url: null,
    version: "0.1.0",
    author: "",
    requires_key: true,
    state: "missing_config",
    enabled: true,
    fields: [
      { name: "api_key", env_var: `${id.toUpperCase()}_API_KEY`, secret: true, required: true,
        source: "none" }, // prettier-ignore
    ],
    capabilities: [],
    rate_limits: [{ calls: 60, window: "minute" }],
    budget: [],
    circuit: "closed",
    health: "off",
    last_error: null,
    ...over,
  };
}
