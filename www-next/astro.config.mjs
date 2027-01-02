// Static pages only. The pictures, scripts and data stay in ../www and are copied into dist/ by the build.
import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import wwwAssets from "./integrations/www-assets.mjs";

export default defineConfig({
  output: "static",
  devToolbar: { enabled: false },
  build: { inlineStylesheets: "never" },
  integrations: [wwwAssets()],
  vite: { plugins: [tailwindcss()] },
});
