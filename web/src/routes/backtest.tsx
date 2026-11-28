// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { BacktestPage } from "../backtest/backtest-page";

export const Route = createFileRoute("/backtest")({
  component: BacktestPage,
});
