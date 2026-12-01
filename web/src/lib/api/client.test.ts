// SPDX-License-Identifier: AGPL-3.0-or-later
import { api, type Health } from "./client";

describe("api client", () => {
  it("calls the health endpoint with generated types", async () => {
    const health: Health = {
      status: "ok",
      version: "0.0.0",
      mode: "demo",
      storage: { sqlite: true, duckdb: true },
      configured_providers: [],
      demo: false,
    };
    const fetchMock = vi.fn(
      async () =>
        new Response(JSON.stringify({ data: health, meta: { missing_capabilities: [] } }), {
          headers: { "Content-Type": "application/json" },
        }),
    );
    const { data } = await api.GET("/api/v1/health", {
      baseUrl: "http://localhost",
      fetch: fetchMock,
    });

    expect(data?.data.mode).toBe("demo");
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});
