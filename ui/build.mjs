import { build } from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.join(__dirname, "dist");
fs.mkdirSync(distDir, { recursive: true });

const sharedCss = fs.readFileSync(path.join(__dirname, "src", "styles.css"), "utf8");

async function bundleView(entryName, title) {
  const result = await build({
    entryPoints: [path.join(__dirname, "src", `${entryName}.ts`)],
    bundle: true,
    minify: true,
    format: "iife",
    target: ["es2020"],
    write: false,
  });
  const js = result.outputFiles[0].text.replace(/<\/script>/gi, "<\\/script>");
  const html = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>${title}</title>
<style>${sharedCss}</style>
</head>
<body>
<div id="root"></div>
<script>${js}</script>
</body>
</html>
`;
  const outPath = path.join(distDir, `${entryName}.html`);
  fs.writeFileSync(outPath, html, "utf8");
  console.log(`Built ${outPath} (${(Buffer.byteLength(html) / 1024).toFixed(1)} KB)`);
}

await bundleView("sidebar", "Antigravity-codex-bridge 状态");
await bundleView("dashboard", "Antigravity-codex-bridge");
