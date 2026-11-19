// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Wordmark } from "@cerno/ui";

export const Route = createFileRoute("/")({
  component: HomePage,
});

export function HomePage() {
  return (
    <main>
      <Wordmark />
      <p>Open-source research terminal. Not investment advice.</p>
    </main>
  );
}
