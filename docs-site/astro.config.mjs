// SPDX-License-Identifier: AGPL-3.0-or-later
import starlight from "@astrojs/starlight";
import { defineConfig } from "astro/config";

// Placeholder docs site. Full structure per docs/08-open-source-playbook.md §6 lands in P3-07.
export default defineConfig({
  site: "https://moh1tt.github.io",
  base: "/cerno",
  integrations: [
    starlight({
      title: "Cerno",
      description: "Open-source, self-hosted investment research terminal.",
      logo: {
        light: "../assets/logo/cerno-logo-light.png",
        dark: "../assets/logo/cerno-logo-dark.png",
        replacesTitle: true,
      },
      favicon: "/favicon.svg",
      head: [{ tag: "link", attrs: { rel: "icon", href: "/cerno/favicon.ico", sizes: "32x32" } }],
      social: [{ icon: "github", label: "GitHub", href: "https://github.com/moh1tt/cerno" }],
      sidebar: [
        {
          label: "Start here",
          items: [
            { label: "Introduction", slug: "index" },
            { label: "Install", slug: "install" },
            { label: "Keyboard shortcuts", slug: "shortcuts" },
            { label: "Search", slug: "search" },
            { label: "Ticker page", slug: "ticker-page" },
            { label: "Sectors & industries", slug: "taxonomy" },
            { label: "Financial statements", slug: "fundamentals" },
            { label: "Price history", slug: "prices" },
            { label: "Live quotes", slug: "live-quotes" },
          ],
        },
        {
          label: "Providers",
          items: [
            { label: "Demo data", slug: "providers/demo" },
            { label: "SEC EDGAR", slug: "providers/sec-edgar" },
            { label: "OpenFIGI", slug: "providers/openfigi" },
            { label: "Finnhub", slug: "providers/finnhub" },
            { label: "Alpaca", slug: "providers/alpaca" },
            { label: "Financial Modeling Prep", slug: "providers/fmp" },
            { label: "Tiingo", slug: "providers/tiingo" },
            { label: "Polygon.io (Massive)", slug: "providers/polygon" },
            { label: "FRED", slug: "providers/fred" },
            { label: "Alpha Vantage", slug: "providers/alphavantage" },
          ],
        },
      ],
    }),
  ],
});
