// Baut das Frontend für Safari 12 (iPad Air 2013, iOS 12.5).
import * as esbuild from "esbuild";
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

const out = process.env.OUT_DIR || "dist";
const version = process.env.APP_VERSION || String(Date.now());
mkdirSync(out, { recursive: true });

const common = {
  bundle: true,
  minify: true,
  sourcemap: false,
  target: ["safari12"],
  format: "iife",
  logLevel: "info",
};

const builds = [
  { ...common, entryPoints: ["src/main.js"], outfile: `${out}/app.js` },
  { ...common, entryPoints: ["src/styles.css"], outfile: `${out}/app.css` },
  { ...common, entryPoints: ["settings/settings.js"], outfile: `${out}/settings.js` },
  { ...common, entryPoints: ["settings/settings.css"], outfile: `${out}/settings.css` },
];

function html() {
  for (const [src, dst] of [["src/index.html", "index.html"], ["settings/settings.html", "settings.html"]]) {
    writeFileSync(`${out}/${dst}`, readFileSync(src, "utf8").replaceAll("__VERSION__", version));
  }
  copyFileSync("src/icon.png", `${out}/icon.png`);
}

if (process.argv.includes("--watch")) {
  for (const b of builds) (await esbuild.context(b)).watch();
  html();
} else {
  await Promise.all(builds.map((b) => esbuild.build(b)));
  html();
}
