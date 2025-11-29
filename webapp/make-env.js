// Create webapp/env.js from MAPBOX token in environment or ../.env.
const fs = require("fs");
const path = require("path");

const envPath = path.resolve(__dirname, "..", ".env");
const outPath = path.resolve(__dirname, "env.js");

function readEnvFile(tokenKeys) {
  if (!fs.existsSync(envPath)) return null;
  const lines = fs.readFileSync(envPath, "utf8").split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const [key, ...rest] = trimmed.split("=");
    if (tokenKeys.includes(key)) {
      return rest.join("=").replace(/^['"]|['"]$/g, "");
    }
  }
  return null;
}

const TOKEN_KEYS = ["MAPBOX_TOKEN", "MAPBOX_API_KEY", "MAPBOX_ACCESS_TOKEN"];
let token =
  process.env.MAPBOX_TOKEN ||
  process.env.MAPBOX_API_KEY ||
  process.env.MAPBOX_ACCESS_TOKEN ||
  readEnvFile(TOKEN_KEYS);

if (!token) {
  console.error(
    "Mapbox token not found. Set MAPBOX_TOKEN (or MAPBOX_API_KEY) env var or add it to ../.env."
  );
  process.exit(1);
}

const content = `window.MAPBOX_TOKEN = "${token}";\n`;
fs.writeFileSync(outPath, content, "utf8");
console.log(`Wrote ${path.relative(process.cwd(), outPath)} with Mapbox token.`);
