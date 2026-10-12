#!/usr/bin/env bash
# engine/scripts/build-web.sh: the engine for the web -> engine/web/pkg (browser) and engine/web/pkg-node (tests)
set -euo pipefail
cd "$(dirname "$0")/.."
command -v wasm-pack >/dev/null || cargo install wasm-pack
wasm-pack build ffi/web --release --target web --out-dir ../../web/pkg
wasm-pack build ffi/web --release --target nodejs --out-dir ../../web/pkg-node
echo "web: web/pkg"
