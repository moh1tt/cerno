// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Wordmark } from "@cerno/ui";

export const Route = createFileRoute("/")({
  component: HomePage,
});

// Placeholder until the app shell and Home land (P0-07b, P1-08).
export function HomePage() {
  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-6">
      <div className="flex flex-col items-center gap-3 text-center">
        <h1>
          <Wordmark className="[&_svg]:size-8 [&>span]:text-panel" />
        </h1>
        <p className="text-body text-secondary">
          Open-source research terminal. Not investment advice.
        </p>
      </div>
    </main>
  );
}
