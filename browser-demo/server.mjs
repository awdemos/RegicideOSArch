// Serves the RegicideOSArch unkernel browser demo on 127.0.0.1:8091.
// Routes:
//   /           -> demo/index.html (the page)
//   /dist/*     -> unkernel package dist (web.mjs, _chunks, unkernel.wasm, ...)
//   /img/*      -> the ext4 image, read lazily with Range requests (mandatory)
// Every response carries the cross-origin-isolation headers required for
// SharedArrayBuffer (COOP same-origin + COEP require-corp).
import http from "http";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const DIST = "/tmp/unkernel-work/node_modules/unkernel/dist";
const VENDOR = "/tmp/unkernel-work/node_modules/@xterm/xterm";
const FIT = "/tmp/unkernel-work/node_modules/@xterm/addon-fit/lib/addon-fit.mjs";
const IMAGE = "/home/andrewh/code/RegicideOSArch/build-system/arch/output/regicide-arch-arm64.ext4";
const PORT = 8091;
const HOST = process.env.HOST || "127.0.0.1";

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".wasm": "application/wasm",
  ".map": "application/json",
  ".json": "application/json",
  ".css": "text/css",
  ".png": "image/png",
  ".svg": "image/svg+xml",
};

function sendHeaders(res, extra) {
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
  res.setHeader("Cache-Control", "no-store");
  for (const [k, v] of Object.entries(extra || {})) res.setHeader(k, v);
}

function sendFile(req, res, file, headOnly) {
  const st = fs.statSync(file);
  const size = st.size;
  const ext = path.extname(file).toLowerCase();
  const type = MIME[ext] || "application/octet-stream";
  const range = req.headers.range;
  if (!range) {
    sendHeaders(res, { "Content-Type": type, "Content-Length": size });
    if (headOnly) { res.end(); return; }
    fs.createReadStream(file).pipe(res);
    return;
  }
  const m = /^bytes=(\d*)-(\d*)$/.exec(range.trim());
  if (!m) { res.statusCode = 416; sendHeaders(res); res.end(); return; }
  const [, fromStr, toStr] = m;
  if (fromStr === "" && toStr === "") { res.statusCode = 416; sendHeaders(res); res.end(); return; }
  let start, end;
  if (fromStr === "") { // suffix range
    const len = parseInt(toStr, 10);
    start = Math.max(size - len, 0);
    end = size - 1;
  } else {
    start = parseInt(fromStr, 10);
    end = toStr === "" ? size - 1 : Math.min(parseInt(toStr, 10), size - 1);
  }
  if (isNaN(start) || start > end || start >= size) {
    res.statusCode = 416; sendHeaders(res, { "Content-Range": `bytes */${size}` }); res.end(); return;
  }
  const len = end - start + 1;
  sendHeaders(res, {
    "Content-Type": type,
    "Content-Length": len,
    "Content-Range": `bytes ${start}-${end}/${size}`,
  });
  res.statusCode = 206;
  if (headOnly) { res.end(); return; }
  fs.createReadStream(file, { start, end }).pipe(res);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const p = url.pathname;
  const headOnly = req.method === "HEAD";
  try {
    if (p === "/" || p === "/index.html") {
      return sendFile(req, res, path.join(ROOT, "index.html"), headOnly);
    }
    if (p.startsWith("/dist/")) {
      const rel = p.slice("/dist/".length);
      const file = path.join(DIST, rel);
      if (!file.startsWith(DIST) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
        res.statusCode = 404; sendHeaders(res); return res.end("not found");
      }
      return sendFile(req, res, file, headOnly);
    }
    if (p === "/vendor/xterm.js") {
      return sendFile(req, res, path.join(VENDOR, "lib", "xterm.js"), headOnly);
    }
    if (p === "/vendor/xterm.css") {
      return sendFile(req, res, path.join(VENDOR, "css", "xterm.css"), headOnly);
    }
    if (p === "/vendor/xterm-fit.mjs") {
      return sendFile(req, res, FIT, headOnly);
    }
    if (p.startsWith("/img/")) {
      const rel = p.slice("/img/".length);
      if (rel !== "regicide-arch-arm64.ext4") {
        res.statusCode = 404; sendHeaders(res); return res.end("not found");
      }
      return sendFile(req, res, IMAGE, headOnly);
    }
    res.statusCode = 404; sendHeaders(res); res.end("not found");
  } catch (e) {
    res.statusCode = 500; sendHeaders(res); res.end(String(e && e.message || e));
  }
});

server.on("error", (e) => { console.error("server error:", e.message); process.exit(1); });
server.listen(PORT, HOST, () => {
  console.log(`serving on http://${HOST}:${PORT}/ (page /, dist /dist/, vendor /vendor/xterm.js, image /img/regicide-arch-arm64.ext4)`);
});
