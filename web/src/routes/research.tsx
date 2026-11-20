// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/research")({
  component: ResearchPage,
});

function ResearchPage() {
  return (
    <Placeholder
      title="Research"
      description="News, filings and social posts scored for sentiment, plus your notes."
      arrives="Phase 2"
      layout="feed"
    />
  );
}
