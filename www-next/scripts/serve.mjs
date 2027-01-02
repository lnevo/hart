// Serve dist/, and anything it lacks (the pages outside the trial) from ../www.
// Usage: npm run serve [-- PORT]
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const roots = [path.join(here, "../dist"), path.join(here, "../../www")];
const port = Number(process.argv[2] ?? 8770);
const types = {
  ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript",
  ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon", ".pdf": "application/pdf",
};

http
  .createServer((req, res) => {
    let rel = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (rel.endsWith("/")) rel += "index.html";
    for (const root of roots) {
      const file = path.join(root, path.normalize(rel));
      if (file.startsWith(path.resolve(root)) && fs.existsSync(file) && fs.statSync(file).isFile()) {
        res.writeHead(200, { "content-type": types[path.extname(file)] ?? "application/octet-stream" });
        return fs.createReadStream(file).pipe(res);
      }
    }
    // Pages the site build writes are not in the source tree; send those to the live site.
    if (rel.endsWith(".html")) return res.writeHead(302, { location: `https://www.hartrailroad.com${rel}` }).end();
    res.writeHead(404).end("not found");
  })
  .listen(port, "127.0.0.1", () => console.log(`http://127.0.0.1:${port}/`));
