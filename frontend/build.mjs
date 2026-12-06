// esbuild bundle + Tailwind CSS -> dist/ (served by FastAPI at /).
import * as esbuild from "esbuild";
import { execSync, spawn } from "child_process";
import { copyFileSync, mkdirSync } from "fs";

const watch = process.argv.includes("--watch");
mkdirSync("dist", { recursive: true });
copyFileSync("index.html", "dist/index.html");

const opts = {
  entryPoints: ["src/main.tsx"],
  bundle: true,
  minify: true,
  outdir: "dist",
  jsx: "automatic",
  loader: { ".css": "empty" },
  define: { "process.env.NODE_ENV": '"production"' },
  target: "es2020",
  logLevel: "info",
};

if (watch) {
  spawn("npx", ["@tailwindcss/cli", "-i", "src/styles.css", "-o", "dist/main.css", "--watch"], { stdio: "inherit" });
  (await esbuild.context(opts)).watch();
} else {
  execSync("npx @tailwindcss/cli -i src/styles.css -o dist/main.css --minify", { stdio: "inherit" });
  await esbuild.build(opts);
}
