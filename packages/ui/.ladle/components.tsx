// SPDX-License-Identifier: AGPL-3.0-or-later
import type { GlobalProvider } from "@ladle/react";
import { useEffect } from "react";

import "./ladle.css";
import { TooltipProvider } from "../src/components/tooltip";

/** Mirror Ladle's theme switch onto `data-theme`, which the tokens key off. */
export const Provider: GlobalProvider = ({ children, globalState }) => {
  const theme = globalState.theme === "light" ? "light" : "dark";
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  return (
    <TooltipProvider>
      <div className="min-h-screen bg-canvas p-6 text-primary">{children}</div>
    </TooltipProvider>
  );
};
