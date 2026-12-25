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
ln -sfn ../fixtures/out/worn/outfits outfits  # (parts v2: engine/fixtures/worn_reference.py)
ln -sfn ../fixtures/out/worn/v2 v2  # (their kit and items, for the engine to bend)
# the old link to the sample plans: the example reads chat_samples.json now (a real folder is not ours to delete)
if [ -L performances ]; then
  rm performances
elif [ -e performances ]; then
  echo "engine/web/performances 는 링크가 아니라 실제 폴더라서 지우지 않는다. 예제는 쓰지 않으니 직접 지워도 된다." >&2
fi
python3 -m http.server 8790 --bind 127.0.0.1
