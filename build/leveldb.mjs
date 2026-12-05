// LevelDB packs <-> JSON sources, with the official Foundry CLI.
//   node build/leveldb.mjs unpack <packs-dir> <json-dir>   every pack folder into <json-dir>/<pack>/*.json
//   node build/leveldb.mjs pack <json-dir> <packs-dir>     every <json-dir>/<pack> into <packs-dir>/<pack>
import { compilePack, extractPack } from "@foundryvtt/foundryvtt-cli";
import fs from "node:fs";
import path from "node:path";

const [mode, from, to] = process.argv.slice(2);
if (!["pack", "unpack"].includes(mode) || !from || !to) {
  console.error("usage: node build/leveldb.mjs pack|unpack <from> <to>");
  process.exit(2);
}
for (const name of fs.readdirSync(from).sort()) {
  const src = path.join(from, name);
  if (!fs.statSync(src).isDirectory()) continue;
  const dst = path.join(to, name);
  fs.rmSync(dst, { recursive: true, force: true });
  fs.mkdirSync(dst, { recursive: true });
  if (mode === "unpack") {
    fs.rmSync(path.join(src, "LOCK"), { force: true });
    await extractPack(src, dst, { log: false, clean: true });
  } else {
    await compilePack(src, dst, { log: false, recursive: false });
  }
}
