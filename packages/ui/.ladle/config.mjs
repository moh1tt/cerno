// SPDX-License-Identifier: AGPL-3.0-or-later
/** @type {import('@ladle/react').UserConfig} */
export default {
  stories: "src/**/*.stories.tsx",
  viteConfig: ".ladle/vite.config.mjs",
  defaultStory: "foundations--tokens",
  addons: { theme: { enabled: true, defaultState: "dark" }, width: { enabled: true } },
};
