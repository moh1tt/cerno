// SPDX-License-Identifier: AGPL-3.0-or-later
// Ladle bundles its own Vite; it only needs the Tailwind plugin.
import tailwindcss from "@tailwindcss/vite";

export default { plugins: [tailwindcss()] };
