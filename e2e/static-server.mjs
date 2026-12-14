// Serves ../frontend exactly like nginx would: the Content-Security-Policy is read from
// frontend/nginx.conf (single source of truth), so any CSP violation fails the browser tests.
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(fileURLToPath(new URL("../frontend/", import.meta.url)));
const nginx = await readFile(join(root, "nginx.conf"), "utf8");
const apiOrigin = process.env.API_ORIGIN ?? "http://localhost:8000";
// nginx.conf is a template; render the one placeholder the way the container does.
const csp = nginx
  .match(/add_header\s+Content-Security-Policy\s+"([^"]+)"/)?.[1]
  ?.replaceAll("${API_ORIGIN}", apiOrigin);
if (!csp) throw new Error("Content-Security-Policy not found in frontend/nginx.conf");

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
};

createServer(async (req, res) => {
  try {
    let path = decodeURIComponent(new URL(req.url, "http://localhost").pathname);
    if (path.endsWith("/")) path += "index.html";
    const file = resolve(root, `.${path}`);
    if (!file.startsWith(root + sep)) {
      res.writeHead(403).end("Forbidden");
      return;
    }
    const body = await readFile(file);
    res.writeHead(200, {
      "Content-Type": TYPES[extname(file)] ?? "application/octet-stream",
      "Content-Security-Policy": csp,
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    });
    res.end(body);
  } catch {
    res.writeHead(404).end("Not found");
  }
}).listen(8080);