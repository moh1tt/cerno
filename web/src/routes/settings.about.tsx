// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Skeleton, StatGrid, Wordmark } from "@cerno/ui";

import { useHealth } from "../lib/api/use-health";
import { PageHeader } from "../pages/placeholder";

export const Route = createFileRoute("/settings/about")({
  component: AboutPage,
});

function AboutPage() {
  const { data } = useHealth();
  const value = (v: string | undefined) => v ?? <Skeleton className="h-4 w-16" />;
  return (
    <div className="flex max-w-2xl flex-col gap-5 p-4 md:p-6">
      <PageHeader title="About" />
      <section className="flex flex-col gap-4 rounded-card border border-subtle bg-surface p-4">
        <Wordmark />
        <StatGrid
          columns={3}
          items={[
            { label: "Version", value: value(data?.version) },
            { label: "Mode", value: value(data && (data.mode === "demo" ? "Demo data" : "Live")) },
            {
              label: "Storage",
              value: value(data && (data.status === "ok" ? "Healthy" : "Degraded")),
            },
          ]}
        />
        <p className="text-body text-secondary">
          Open-source, self-hosted research terminal. App licensed AGPL-3.0-or-later; plugin SDK
          Apache-2.0; graph data CC BY 4.0.{" "}
          <a
            href="https://github.com/moh1tt/cerno"
            className="text-accent hover:underline"
            rel="noreferrer"
            target="_blank"
          >
            Source code
          </a>
        </p>
        <p className="text-body font-medium">
          Research software. Nothing it shows is investment advice.
        </p>
      </section>
    </div>
  );
}
