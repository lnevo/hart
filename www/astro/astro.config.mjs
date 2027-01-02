// Static pages only: each src/pages/x.astro is published as x.html. The pictures, scripts and data stay in www/;
// the site build (www/scripts/astro_site.py) runs this and puts the pages among them.
import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import { writeShared } from "./shared-css.mjs";

writeShared();

export default defineConfig({
  output: "static",
  // why: the site build's later stages and the page checks read the HTML, and "jsx" trimming drops spaces between links
  compressHTML: false,
  devToolbar: { enabled: false },
  build: { format: "preserve", inlineStylesheets: "never" },
  vite: { plugins: [tailwindcss()] },
});
