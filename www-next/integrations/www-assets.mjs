// After the build, copy from ../www what the built pages ask for: scripts, data, pictures and the card thumbnails.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";
import { WWW, read } from "../src/lib/www.mjs";

const SCRIPTS = ["a11y", "ai-topic", "home", "home-helix", "nav", "search", "theme", "video"];
const DATA = ["articles", "voices"];

export default function wwwAssets() {
  return {
    name: "www-assets",
    hooks: {
      "astro:build:done": async ({ dir, logger }) => {
        const dist = fileURLToPath(dir);
        const put = (rel, data) => {
          const out = path.join(dist, rel);
          fs.mkdirSync(path.dirname(out), { recursive: true });
          data === undefined ? fs.copyFileSync(path.join(WWW, rel), out) : fs.writeFileSync(out, data);
        };
        SCRIPTS.forEach((n) => put(`js/${n}.js`));
        DATA.forEach((n) => put(`data/${n}.json`));

        // As the public site's build leaves it: no engineering desk, no localhost tools.
        const site = JSON.parse(read("data/site.json"));
        delete site.tools;
        put("data/site.json", JSON.stringify({ ...site, engDesk: "", public: true }, null, 2));

        const wanted = new Set();
        const look = (rel) => {
          const text = fs.readFileSync(path.join(dist, rel), "utf8");
          for (const [ref] of text.matchAll(/assets\/[\w./-]+\.(?:jpe?g|png|webp|svg|ico)/g)) wanted.add(ref);
        };
        for (const file of fs.readdirSync(dist, { recursive: true })) if (/\.(html|css)$/.test(file)) look(file);

        const share = JSON.parse(read("scripts/share-cards.json"));
        const sources = [...Object.values(share.cards), ...Object.values(share.links ?? {})].map((c) => c.image);
        let copied = 0;
        for (const ref of wanted) {
          if (fs.existsSync(path.join(WWW, ref))) put(ref);
          else if (ref.startsWith("assets/share/thumbs/")) {
            const stem = path.basename(ref, ".jpg");
            const source = sources.find((s) => path.basename(s, path.extname(s)) === stem);
            const small = sharp(path.join(WWW, source)).resize(560, 560, { fit: "inside" }).jpeg({ quality: 82 });
            put(ref, await small.toBuffer());
          } else throw new Error(`${ref} is not in www/`);
          copied++;
        }
        logger.info(`copied ${copied} pictures from www/`);
      },
    },
  };
}
