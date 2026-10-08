#!/usr/bin/env bash
# engine/scripts/serve-web.sh: the web example on http://127.0.0.1:8790 (the bundle and the sample chats from engine/fixtures/out)
set -euo pipefail
cd "$(dirname "$0")/../web"
if [ ! -d ../fixtures/out/bundle ]; then
  echo "engine/fixtures/out/bundle 이 없다. 먼저 engine/scripts/fixtures.sh 를 돌린다." >&2
  exit 1
fi
if [ ! -f ../fixtures/out/planner/chat_samples.json ]; then
  echo "engine/fixtures/out/planner/chat_samples.json 이 없다. 먼저 engine/scripts/fixtures.sh 를 돌린다." >&2
  exit 1
fi
ln -sfn ../fixtures/out/bundle bundle
ln -sfn ../fixtures/out/planner/chat_samples.json chat_samples.json
rm -f performances # the old link: the example reads chat_samples.json now
python3 -m http.server 8790 --bind 127.0.0.1
