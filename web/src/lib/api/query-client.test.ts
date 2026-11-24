// SPDX-License-Identifier: AGPL-3.0-or-later
import { MutationObserver, QueryObserver, onlineManager } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "./query-client";

afterEach(() => onlineManager.setOnline(true));

describe("createQueryClient", () => {
  it("runs mutations while the browser reports offline", async () => {
    onlineManager.setOnline(false);
    const fn = vi.fn(() => Promise.resolve("ok"));
    const observer = new MutationObserver(createQueryClient(), { mutationFn: fn });
    await expect(observer.mutate()).resolves.toBe("ok");
    expect(fn).toHaveBeenCalledOnce();
  });

  it("runs queries while the browser reports offline", async () => {
    onlineManager.setOnline(false);
    const fn = vi.fn(() => Promise.resolve(42));
    const observer = new QueryObserver(createQueryClient(), { queryKey: ["x"], queryFn: fn });
    await expect(observer.refetch()).resolves.toMatchObject({ data: 42 });
    expect(fn).toHaveBeenCalledOnce();
  });
});
