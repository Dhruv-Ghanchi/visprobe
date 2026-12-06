// esbuild bundle -> dist/ (served by FastAPI at /). `--watch` rebuilds on change; API is proxied by running uvicorn on :8000.
import * as esbuild from "esbuild";
import { copyFileSync, mkdirSync } from "fs";
mkdirSync("dist", { recursive: true });
copyFileSync("index.html", "dist/index.html");
const opts = { entryPoints: ["src/main.tsx"], bundle: true, minify: true, outdir: "dist", jsx: "automatic",
  loader: { ".css": "css" }, define: { "process.env.NODE_ENV": '"production"' }, target: "es2020", logLevel: "info" };
if (process.argv.includes("--watch")) (await esbuild.context(opts)).watch(); else await esbuild.build(opts);
