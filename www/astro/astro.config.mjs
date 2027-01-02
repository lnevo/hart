// Static pages only: each src/pages/x.astro is published as x.html. The pictures, scripts and data stay in www/;
// the site build (www/scripts/astro_site.py) runs this and puts the pages among them.
import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";
import { writeShared, WWW } from "./shared-css.mjs";

writeShared();

// The railroad data the pages are laid out from: astro_site.py hands over its own copies (HART_DATA); astro dev reads www/data
// (make site-data writes the built files there).
const data = process.env.HART_DATA || path.join(WWW, "data");

export default defineConfig({
  output: "static",
  // why: the site build's later stages and the page checks read the HTML, and "jsx" trimming drops spaces between links
  compressHTML: false,
  devToolbar: { enabled: false },
  build: { format: "preserve", inlineStylesheets: "never" },
  vite: { plugins: [tailwindcss()], resolve: { alias: { "@data": data } } },
});
