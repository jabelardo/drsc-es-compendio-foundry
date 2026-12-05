#!/usr/bin/env bash
# Rebuild the Spanish packs: the English compendium (pinned in build/config.json) + DRSC-ES.html
# -> src/<pack>/*.json -> packs/ (LevelDB). Extra arguments go to build/generar.py (e.g. --drsc FILE).
set -euo pipefail
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
conf() { python3 -c "import json,sys; c=json.load(open('build/config.json')); print(c$1)"; }
TAG="$(conf "['upstream']['tag']")"
REPO="$(conf "['upstream']['repo']")"
CACHE=build/cache
UP="$CACHE/upstream-$TAG"
EN="$CACHE/en-$TAG"

[ -d build/node_modules ] || (cd build && npm ci --silent)
if [ ! -d "$UP" ]; then
  git clone -q --depth 1 --branch "$TAG" "$REPO" "$UP"
fi
if [ ! -d "$EN" ]; then
  node build/leveldb.mjs unpack "$UP/packs" "$EN"
fi
python3 build/generar.py --en "$EN" --upstream "$UP" "$@"
node build/leveldb.mjs pack src packs
echo "packs/ rebuilt from src/"
