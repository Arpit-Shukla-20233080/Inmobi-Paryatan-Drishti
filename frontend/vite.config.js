import { fileURLToPath } from "node:url";
import { readdirSync, readFileSync } from "node:fs";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";

const envDir = fileURLToPath(new URL("..", import.meta.url));

function pdfAssets() {
  const assets = new Map();
  for (const directory of ["cmaps", "iccs", "standard_fonts", "wasm"]) {
    const root = new URL("./node_modules/pdfjs-dist/" + directory + "/", import.meta.url);
    for (const filename of readdirSync(root)) {
      assets.set("pdf-assets/" + directory + "/" + filename, new URL(filename, root));
    }
  }
  return {
    name: "local-pdf-assets",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const asset = assets.get(request.url?.slice(1));
        if (!asset) return next();
        response.setHeader("Content-Type", request.url.endsWith(".wasm") ? "application/wasm" : "application/octet-stream");
        response.end(readFileSync(asset));
      });
    },
    generateBundle() {
      for (const [fileName, url] of assets) this.emitFile({type:"asset", fileName, source:readFileSync(url)});
    },
  };
}

export default defineConfig(({ mode }) => {
  const { FRONTEND_PORT = "5173" } = loadEnv(mode, envDir, "FRONTEND_PORT");
  const port = Number(FRONTEND_PORT);
  const apiUrl = new URL(loadEnv(mode, envDir, "VITE_API_BASE_URL").VITE_API_BASE_URL || "http://127.0.0.1:8000");
  if (!["localhost","127.0.0.1","[::1]"].includes(apiUrl.hostname) ||
      !["http:","https:"].includes(apiUrl.protocol) || apiUrl.username || apiUrl.password) {
    throw new Error("Expected a local API origin");
  }
  const headers = {
    "X-Content-Type-Options":"nosniff",
    "Referrer-Policy":"no-referrer",
    "X-Frame-Options":"DENY",
    "Content-Security-Policy":"frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
  };
  const previewPolicy = headers["Content-Security-Policy"] +
    "; default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:;" +
    " style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' blob: data:; connect-src 'self' " + apiUrl.origin;
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error("FRONTEND_PORT must be a valid port");
  }
  return {
    plugins: [react(), tailwind(), pdfAssets()],
    envDir,
    envPrefix: ["VITE_API_BASE_URL", "VITE_ASSISTANT_"],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    server: { host: "127.0.0.1", port, strictPort: true, headers,
      fs: {strict:true, allow:[fileURLToPath(new URL(".", import.meta.url))]} },
    preview: {host:"127.0.0.1",headers:{...headers,"Content-Security-Policy":previewPolicy}},
    test: {environment:"jsdom", setupFiles:["./tests/setup.js"], include:["tests/**/*.test.jsx"], testTimeout:15000},
  };
});
