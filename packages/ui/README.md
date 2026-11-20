# @cerno/ui

Cerno's design system: tokens and core components from
[`docs/04-design-system.md`](../../docs/04-design-system.md) §2–3.

```bash
pnpm -C packages/ui stories   # Ladle on http://localhost:61000 (theme switch in the toolbar)
pnpm -C packages/ui test      # Vitest, including WCAG contrast checks on the tokens
```

## Using it

```ts
import "@cerno/ui/styles.css"; // once, in the app entry
import { DeltaBadge, PriceTicker } from "@cerno/ui";
```

- **Tokens only.** Tailwind's default palette is removed; use `bg-canvas`, `bg-surface`,
  `text-secondary`, `text-up`, `border-subtle`, `bg-heat-p2`, `bg-cat-3`, … Colours are
  CSS variables, so themes switch without a rebuild.
- **Theme, density and palette** are attributes on `<html>`: `data-theme="dark|light"`,
  `data-density="compact|default|comfortable"` (drives `h-row`), `data-palette="cb"`
  (blue/orange up/down for colour-blind users).
- **Type scale:** `text-micro` 11 · `text-dense` 12 · `text-body` 13 · `text-md` 14 ·
  `text-section` 16 · `text-panel` 20 · `text-hero` 28 · `text-display` 40. Use `tnum` on
  numbers.
- **Numbers:** `formatNumber`, `formatSigned`, `formatPercent`, `formatCompact` use a true
  minus (−) and always sign deltas; `heatClass(value, clamp)` maps onto the 9-step scale.

## Adding a component

Put it in `src/components/`, export it from `src/index.ts`, add a story in
`src/stories/`, and cover behaviour in a test. Check both themes in Ladle; every data
component needs loading (`Skeleton`), empty, error and `CapabilityGate` states.
