// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/")({
  component: HomePage,
});

export function HomePage() {
  return (
    <>
      <h1 className="sr-only">Cerno</h1>
      <Placeholder
        title="Home"
        description="Your morning brief: what moved, what matters to your names today, and earnings this week. Research only — not investment advice."
        arrives="Phase 1 · P1-08"
        layout="home"
      />
    </>
  );
}
