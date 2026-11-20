// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/sectors")({
  component: SectorsPage,
});

function SectorsPage() {
  return (
    <Placeholder
      title="Sector rotation"
      description="Relative-rotation graph and sector table: who is leading, lagging, improving or weakening."
      arrives="Phase 2"
      layout="sectors"
    />
  );
}
