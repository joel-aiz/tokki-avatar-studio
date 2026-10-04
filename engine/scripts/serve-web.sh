#!/usr/bin/env bash
# engine/scripts/serve-web.sh: the web example on http://127.0.0.1:8790 (the bundle from engine/fixtures/out)
set -euo pipefail
cd "$(dirname "$0")/../web"
ln -sfn ../fixtures/out/bundle bundle
python3 -m http.server 8790
