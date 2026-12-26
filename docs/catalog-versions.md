# 카탈로그 버전: 맥마다 불러오고, 버전마다 폴더 하나

작성일: 2026-11-19 (1단계), 2026-11-23 (2단계). 설계: `docs/superpowers/specs/2026-11-19-catalog-versions-design.md`. 이 문서는 1단계 코드(`pipeline/catalog_store.py`,
`tools/studio_server.py`의 `/api/catalogs*`, `catalog/studio/boot.js` · `catalogs.js`, `fetch_catalog.sh`)와 2단계 코드(`pipeline/catalog_art.py`,
`catalog_store.load_master`의 이어받기, `/api/manifest`의 `catalog`, 스튜디오의 `items.js` · `itemedit.js` · `avatar.js` 표시)가 하는 일을 적는다. 2단계는 9절, 남은 것은 10절이다.

디자이너가 각자 맥에서 스튜디오를 쓴다. 카탈로그(마스터 json과 에셋)는 git에 없고, 맥마다 마스터 json을 불러와 쓴다. 서비스에 새 카탈로그 버전이
나오면 그 json을 불러와 새 버전 폴더를 만든다. 불러오기는 다른 버전 폴더의 파일을 하나도 바꾸지 않고, 예전 버전으로 언제든 돌아갈 수 있다.
버전 사이에 작업을 합치는 기능은 없다(0.53.0에서 고친 것을 0.52.5로 옮기려면 손으로 한다). 새 버전을 불러올 때 이전 버전에서 가져오는 것만 있다:
설정 파일(1단계)과, 장면(기본 몸·얼굴, 기준 아바타, 레이어 규칙)이 같을 때 그림이 같은 아이템의 모션 조각(2단계, 9절).

## 1. 폴더 구조

```
catalogs/                      (git 제외, .gitignore의 `catalogs/`)
  current                      지금 버전의 폴더 이름 한 줄
  0.52.5/                      버전 폴더 하나 = 불러온 마스터 json 하나
    meta.json                  {"version", "name", "loadedAt", "sourceSha", "from", "items", "slots", "problems", "diff"}
                               ("diff": 불러올 때 지금 버전이 있고 그 버전의 그림을 읽을 수 있었을 때만:
                               {"from", "added", "removed", "changed", "carried", "sameBase", "pending"}, 9절)
    master.json                불러온 json 원본
    catalog.json, assets/      fetch_catalog.py가 내려받은 결과(에셋 주소가 로컬 경로로 바뀐 카탈로그)
    viewer-data.js             build_catalog_viewer.py가 만든 뷰어용 묶음
    accessory_parts.json       이 버전의 아이템 모션 설정
    hair_motion.json           이 버전의 헤어 설정
    art.json                   그림 해시: 해시를 만든 방식(`recipe`), 장면 해시, 아이템마다의 해시(9절). 불러올 때 만든다(2단계 전에 불러온 버전에는 없다)
    reviewed.json              이 버전에서 설정을 저장한 아이템(그림이 바뀌지 않은 아이템도 저장하면 적힌다. 처음 저장할 때 만든다, 9절)
    rigged/                    모션 조각 저장소
    check_runs/  check_cache/  check_store/  check_kept/     점검 기록 · 캐시 · 점검용 조각 · 보관한 기록
  .incoming-<id>/              불러오는 중인 폴더(끝나면 이름이 바뀌어 들어가고, 실패하면 지워진다)
```

- `name`은 폴더 이름이고 `version`은 마스터 json의 `version`이다. `sourceSha`는 불러온 json 내용의 해시(키 순서와 공백이 달라도 같은 json이면 같다),
  `from`은 불러올 때 지금 버전이던 폴더 이름(없으면 `null`)이다.
- 폴더 이름은 `version`에서 영문 · 숫자 · `.` · `_` · `-`만 남기고 나머지는 `_`로 바꿔 32자까지 쓴다. 앞의 `.`는 뗀다. `current`(대소문자 무관)와 이미
  있는 이름이면 `-2`, `-3`을 붙인다.
- `catalogs/`의 위치는 환경 변수 `AVATAR_CATALOGS_DIR`로 바꿀 수 있다(시험이 쓴다).
- 맥 앱에서는 `catalogs/`가 저장소가 아니라 데이터 폴더 `~/Library/Application Support/Avatar Studio/catalogs/`에 있다(`AVATAR_DATA_DIR`, `pipeline/app_paths.py`). `AVATAR_CATALOGS_DIR`가 있으면 그것이 먼저다. 앱은 예전 구조 옮기기(`migrate_legacy`)를 하지 않는다. `docs/studio-app.md`.

## 2. 버전마다 따로인 것과 하나인 것

| 버전 폴더 안에 있어 **버전마다 따로** | 위치 |
|---|---|
| 카탈로그, 에셋, 뷰어 묶음 | `catalog.json`, `assets/`, `viewer-data.js`, `master.json` |
| 아이템 모션 설정 | `accessory_parts.json`, `hair_motion.json` |
| 모션 조각 저장소 | `rigged/` |
| 그림 해시 · 설정을 확인한 아이템 | `art.json`, `reviewed.json` |
| 점검 기록 · 캐시 · 점검용 조각 · 보관 | `check_runs/`, `check_cache/`, `check_store/`, `check_kept/` |

| **버전과 상관없이 하나** (지금 자리 그대로) | 위치 |
|---|---|
| 디자이너가 만든 모션 | `user_motions/` |
| 아바타 모션 시안 · 가져온 Lottie | `build/motion_drafts`, `build/motion_imports` |
| 아이템 버전 히스토리 | `build/item_drafts` |
| 저장한 세트 | `sets/` |
| 카탈로그 설정 파일 | git의 `catalog/`: `fixes.json`, `check_combos.json`, `check_ignores.json`, `check_fixed.json`, `motion_types.json`, `special_limbs.json`, `body_rigs.json` 등 |

- 하나로 두는 것은 버전을 바꿔도 그대로다. 그래서 지금 버전에 없는 아이템을 가리킬 수 있다(세트 카드는 그런 아이템을 「없는 아이템 n개」로 보인다, 9절).
- `catalog/accessory_parts.json` · `catalog/hair_motion.json`은 git에 남아 (1) 시험의 설정, (2) 지금 버전이 없을 때(맥에서 처음 불러올 때) 새 버전이
  복사하는 시작 설정이다. `accessory_parts.json`은 (3) 엔진 기준 파일(`engine/scripts/fixtures.sh`)의 설정이기도 하다. 스튜디오가 읽고 쓰는 곳이 아니다. git 파일을 고치면 시험과 앞으로의
  첫 불러오기가 바뀌고, 스튜디오가 지금 쓰는 버전은 바뀌지 않는다. 스튜디오가 쓰는 설정을 바꾸려면 버전 폴더의 파일을 고치거나 스튜디오에서 저장한다.
- 새 버전은 지금 버전의 `accessory_parts.json` · `hair_motion.json`을 복사해 시작한다(지금 버전이 없으면 `catalog/`의 것). 모션 조각(`rigged/`)은 장면(기본 몸·얼굴, 기준 아바타, 레이어 규칙)이
  이전 버전과 같을 때만, 그림이 이전 버전과 같은 아이템의 것을 복사한다(그림 해시, 9절). 장면이 바뀌었으면 하나도 복사하지 않는다. 나머지 아이템의 조각은
  스튜디오에서 다시 생성해야 한다. 점검 기록은 복사하지 않는다.

## 3. 경로는 `catalog_store` 한 곳에서 읽는다

다른 모듈은 `catalog/...` 같은 고정 경로를 쓰지 않고 `pipeline/catalog_store.py`에서 읽는다(`catalog_json()`, `assets()`, `viewer_data()`,
`settings_path(name)`, `work_path(name, legacy)`). 지금 버전(`active()`)은 호출할 때마다 읽는다.

지금 버전 폴더(`active()`)를 정하는 순서:
1. 환경 변수 `AVATAR_CATALOG_DIR`가 있으면 그 폴더(시험 · 엔진 기준 파일 · 한 카탈로그에만 돌리는 도구).
2. 없으면 `catalogs/current`가 가리키는 폴더(폴더 하나의 이름만 받는다. 경로 문자가 있으면 없는 것으로 본다).
3. 그것도 없으면 `None`: 카탈로그 없음. `catalog_json()` 등은 `NoCatalog`(「카탈로그를 먼저 불러오세요」)를 낸다.

`meta.json`이 있는 폴더가 버전 폴더다. `AVATAR_CATALOG_DIR`가 `meta.json` 없는 폴더(시험 고정본)를 가리키면 설정은 git의 `catalog/`에서,
작업(`rigged/` 등)은 예전 자리(`catalog/rigged`, `build/check_*`, `check_kept/`)에서 읽는다.
기존 환경 변수(`AVATAR_RIGGED_DIR`, `AVATAR_ACCESSORY_PARTS`, `AVATAR_HAIR_MOTION`, `AVATAR_CHECK_CACHE` · `_RUNS` · `_KEPT` · `_STORE`)는 위 순서보다 먼저 쓴다.

**전환은 서버를 다시 시작해서 한다.** 카탈로그 파일(`catalog.json`, `viewer-data.js`, `assets/`)은 요청마다 지금 버전에서 읽지만, 작업 · 설정 경로
(`catalog_rig.RIGGED`, `checks.CACHE`, `check_all.RUNS` · `KEPT` · `STORE`, `accessories.ACCESSORY_PARTS`, `hair_motion.HAIR_MOTION`)는 모듈을 import할 때
정해지고, 서버는 리그 · 연기 상태를 메모리에 들고 있다. 그래서 스튜디오의 전환은 `catalogs/current`를 쓴 뒤 서버가 같은 인자로 자기 자신을 다시 실행한다
(`os.execv`, `studio_server.restart`).

**서버는 켤 때의 버전을 끝까지 쓴다.** 서버는 시작할 때(예전 구조 옮기기 뒤) 지금 버전을 고정한다(`catalog_store.pin`): 환경 변수
`AVATAR_CATALOG_DIR`를 그 버전 폴더로, `AVATAR_CATALOG_PINNED=1`(서버가 스스로 정한 값이라는 표시)을 정하고 한 번 다시 실행한다. 그래서 import 때 정해지는
경로, 요청마다 읽는 카탈로그 파일, 작업이 띄우는 프로세스가 모두 같은 버전을 본다. 카탈로그가 없을 때는 `AVATAR_CATALOG_PINNED=1`만 정해 「카탈로그 없음」을
고정한다. 터미널에서 `catalogs/current`를 바꿔도 이 서버는 다시 시작할 때까지 그대로다. 스튜디오의 전환은 다시 실행하기 직전에 이 고정을 풀고
(`catalog_store.unpin`), 다시 실행된 서버가 새 `catalogs/current`를 고정한다. 밖에서 준 `AVATAR_CATALOG_DIR`(`AVATAR_CATALOG_PINNED` 없음: 시험,
한 폴더로 띄운 스튜디오)는 고정하지도 풀지도 않고 그대로 쓴다.

## 4. 쓰는 법

### 처음 열 때

카탈로그가 없으면(`catalogs/current`가 없고 불러온 버전이 없음) 스튜디오 페이지 전체가 「카탈로그 없음 · 카탈로그 불러오기」 화면이다
(`catalog/studio/boot.js`가 `catalogs.js`만 올리고 나머지 스튜디오 스크립트는 올리지 않는다). 서버 없이 `file://`로 연 페이지는 「스튜디오 서버로 열어야 합니다」를 보인다.
서버는 이때 `/viewer-data.js`에 빈 값(`window.AVATAR_CATALOG = null` ...)을 주고, `/assets/...`는 404, 카탈로그가 필요한 API는 409
`{"error": "카탈로그를 먼저 불러오세요", "noCatalog": true}`로 답한다.

### 불러오기 (스튜디오)

흐름은 파일 → 확인 → 작업 → 전환 → 서버 재시작 → 페이지 새로 읽기다.

1. 「카탈로그 불러오기」(없을 때) 또는 헤더 「카탈로그 ▾」 → 「다른 카탈로그 불러오기」로 마스터 json 파일을 고른다. 페이지가 10MB 이하, JSON 객체,
   `version`(글) · `slots`(객체) · `tabs`(배열)가 있는지 먼저 본다.
2. 확인 창: 「0.53.0을 불러옵니다 · 슬롯 27개 · 아이템 534개」. 확인하면 `POST /api/catalogs/load`로 보낸다.
3. 서버가 같은 검사를 다시 하고(`catalog_store.check_master`), 같은 내용의 버전이 이미 있으면 작업 없이 `{"same": 이름}`을 돌려준다. 페이지는
   「이미 불러온 버전입니다. 그 버전으로 바꿀까요?」를 묻는다. 아니면 작업(`action: "catalog"`, 일반 작업 큐)을 올리고 에셋을 내려받는 동안 진행(`에셋 n/m`)을 보인다. 에셋을 다 받은 뒤 그림을 해시하고 모션 조각을 복사하는 동안은
   「그림을 비교하고 모션 조각을 가져오는 중」(이전 버전이 없으면 「그림을 확인하는 중」)을 보인다(`load_master`의 `say`).
4. 작업이 끝나면(에셋을 모두 받은 뒤) 페이지가 이전 버전(불러올 때 지금 버전이던 것)과 비교한 요약을 보이고 전환할지 묻는다(2026-11-23 사용자 결정: 차이는 받은 뒤,
   전환 전에 보인다. 받기 전 확인 창은 그대로다). 확인하면 그 버전으로 전환한다(아래 「전환 · 지우기」).

   ```
   「0.53.0」을 불러왔습니다.
   0.52.5와 비교: 아이템 추가 12개 · 삭제 2개 · 그림 바뀜 30개
   모션 조각을 그대로 가져온 아이템 480개, 나머지는 스튜디오에서 다시 생성합니다.
   이 버전으로 바꿀까요?
   ```
   - 「가져온 아이템」 개수는 조각을 복사한 아이템의 수다. 기본 몸(`base/-`)은 세지 않는다. 이전 버전이 조각을 만든 뒤 바뀐 모션의 조각은 가져와도 낡은 것으로 보이므로
     스튜디오에서 다시 만든다.
   - 장면이 바뀌었으면(`sameBase`가 false) 셋째 줄이 「기본 몸·얼굴, 기준 아바타의 아이템이나 레이어 규칙이 바뀌어 모션 조각을 모두 다시 생성해야 합니다.」다.
     장면은 기본 몸·얼굴만이 아니라 레이어 규칙과 표, 기준 아바타의 아이템, 기준 조합에 없는 슬롯의 기본 아이템까지 포함한다(9절).
   - 이전 버전이 없었거나, 있어도 그 버전의 그림을 읽을 수 없어 `diff`가 없으면(요약할 것이 없음) 「「0.53.0」을 불러왔습니다. 이 버전으로 바꿀까요?」만 묻는다.
   - 취소하면 그 버전은 불러온 채로 남고 상태 줄에 「불러왔습니다. 「카탈로그 ▾」에서 바꿀 수 있습니다」가 뜬다.
   - **예외: 「카탈로그 없음」 화면의 첫 불러오기**는 묻지 않고 바로 전환한다. 비교할 이전 버전이 없고, 취소해도 바꿀 「카탈로그 ▾」가 그 화면에 없기 때문이다.

불러오기는 지금 버전을 바꾸지 않는다. 전환이 따로 한 단계이고, 스튜디오의 흐름이 이어서 부를 뿐이다.

### 전환 · 지우기 (스튜디오)

- 헤더 「카탈로그 ▾」에 불러온 버전이 최근에 불러온 순으로 나온다(불러온 날짜, 지금 것은 「사용 중」). 다른 버전을 누르면 확인 후 전환한다.
  `POST /api/catalogs/switch` → 서버가 `catalogs/current`를 쓰고 `{"restarting": true}`를 보낸 뒤 0.3초 있다가 다시 실행한다. 페이지는 0.5초마다
  `/api/catalogs`를 물어(최대 60초) `current`가 그 이름이 되고 서버가 한 번 끊겼다 돌아온 것(또는 2초가 지난 것)을 확인하면 새로 읽는다. 예전 서버는
  0.3초 동안 자기가 쓰던 버전을 답하므로, 기다림이 필요한 것은 지금 버전으로 다시 바꿀 때(같은 마스터를 다시 불러와 「그 버전으로 바꿀까요?」)뿐이다.
- 「지우기」는 지금 쓰지 않는 버전에만 있다. 그 버전 폴더가 설정과 작업(모션 조각 · 점검 기록)째 지워진다.
- 생성 · 점검 · 만들기 작업이 대기 중이거나 돌고 있으면(어느 큐든) 전환과 지우기는 409 「작업이 끝나면 바꿀 수 있습니다」로 거절한다. 서버가 쓰는 버전과
  `catalogs/current`가 가리키는 버전(다음에 켤 때 쓸 버전)은 지울 수 없다(400). 이름은 대소문자를 가리지 않고 비교한다(맥의 폴더는 `V1`과 `v1`을 같게 본다).
  불러오기는 이미 불러오는 작업이 있으면 409다.
- 세 POST는 모션 만들기 엔드포인트처럼 이 서버의 페이지에서 온 JSON만 받는다(다른 `Origin`은 403, JSON이 아니면 415). 이름은 목록에 있는 것만 받는다.

### 터미널

```
./fetch_catalog.sh <master.json> [--base-url URL]         새 버전으로 불러오고 지금 버전으로 둔다(스튜디오와 같은 함수)
.venv/bin/python pipeline/catalog_store.py load <master.json> [--use]   새 버전으로 불러온다(--use: 지금 버전으로도 둔다)
.venv/bin/python pipeline/catalog_store.py list           불러온 버전(* = 지금 버전)
.venv/bin/python pipeline/catalog_store.py use <이름>      지금 버전을 바꾼다
```

터미널에서 `use` 또는 `fetch_catalog.sh`(`load --use`)로 지금 버전을 바꾼 뒤에는 스튜디오를 다시 실행한다(`./studio.sh --open`). 이미 돌고 있는 서버는 다시 실행하기
전까지 켤 때의 버전을 그대로 쓴다(3절의 고정). 「카탈로그 ▾」의 「사용 중」도 그 버전이다. 스튜디오의 「카탈로그 ▾」 메뉴로 바꾸면 서버가 스스로 다시 실행한다.
같은 내용의 마스터는 다시 만들지 않고 「already loaded as <이름>」으로 그 버전을 쓴다.

## 5. 불러오기가 만드는 것

`catalog_store.load_master`가 한다.

1. `check_master`: JSON 객체, `version` · `slots` · `tabs`, 10MB 이하, 에셋 주소는 https이고 경로가 올바르며 호스트가 S3(`.amazonaws.com`) 또는
   `.env.local`의 `AVATAR_ASSET_BASE_URL` 호스트일 것. 걸리면 아무것도 만들기 전에 한국어 오류 문구와 함께 400으로 거절한다.
2. `catalogs/.incoming-<임의>/`에 `master.json`, 내려받은 에셋(`assets/`), 뷰어 묶음(`viewer-data.js`, `catalog.json`), 설정 복사, 그림 해시(`art.json`),
   이전 버전에서 가져온 모션 조각(`rigged/`), `meta.json`(지금 버전이 있었으면 `diff`도)을 차례로 만든다.
   에셋을 받은 뒤 쓸 수 없는 에셋을 찾는다(`asset_problems`): 받지 못한 파일, 그리고 내용이 자리와 맞지 않는 파일(`build_catalog_viewer.unreadable`:
   `.svg`·`.lottie`는 애니메이션이 든 dotLottie zip 또는 UTF-8 글이고 `.svg`는 `<svg` 태그가 있어야 하며, `.png`는 PNG여야 한다).
   - 아이템 레이어의 에셋이면 그 아이템을 `catalog.json`에서 빼고(그 아이템이 슬롯·아이템 그룹의 기본이면 기본도 뺀다), `meta.json`의 `problems`에
     `{"item": "슬롯/아이디", "layer", "asset", "url", "reason"}`로 남긴다. `master.json`은 받은 그대로 둔다. `items`는 뺀 뒤의 아이템 수다.
   - 아이템 밖의 에셋(기본 몸·얼굴, 아이템 그룹 썸네일 등)이면 불러오기 전체가 실패한다(「아이템이 아닌 에셋(...) n개를 쓸 수 없습니다」).
     네트워크가 끊겨 아무것도 받지 못하면 기본 몸도 받지 못하므로 여기서 실패한다.
   - `art.json`, 가져온 조각, `diff`의 내용은 9절. 이전 버전 폴더는 읽기만 하고 아무것도 쓰지 않는다. 그 폴더의 그림을 읽을 수 없으면 비교와 가져오기 없이
     (`diff` 없이) 불러온다. 새 폴더의 그림을 읽을 수 없으면 불러오기가 실패한다.
3. 넣기 전에 온전한지 본다(`check_whole`): `master.json`이 있고, `catalog.json`이 가리키는 에셋(`assets/...`)이 모두 디스크에 있고, 뷰어 묶음이 뺀 아이템이
   없어야 한다(`build_catalog_viewer.build`가 돌려주는 `dropped`). 아니면 「카탈로그를 다 받지 못했습니다(...). 다시 불러와 주세요」로 실패한다.
4. 끝나면 폴더 이름 하나를 바꿔 `catalogs/<이름>/`으로 넣는다(`os.rename`, 한 번에).

- 실패하면 `.incoming-*` 폴더는 지워지고 목록에 아무것도 남지 않는다. 어떤 단계에서 실패해도 같다. 그래서 목록의 버전은 항상 온전하다
  (뺀 아이템은 `catalog.json`에 없으므로 스튜디오·파이프라인·점검 어디에도 나오지 않는다).
- 뺀 아이템이 있으면 스튜디오 상단의 카탈로그 정보 뒤, 「카탈로그 ▾」 앞에 「⚠ 빠진 아이템 n개」가 뜨고, 누르면 아이템마다 레이어 · 에셋 · 이유 · 주소를
  보인다(`catalogs.js`의 `renderCatalogProblems`, 지금 쓰는 버전의 `problems`). 터미널(`./fetch_catalog.sh`)은 불러온 뒤 같은 목록을 찍는다.
  받지 못한 파일은 네트워크 문제일 수 있으나, 같은 마스터는 「이미 불러온 버전」이 되므로 다시 받으려면 그 버전을 지우고 다시 불러온다.
  내용이 잘못된 파일(예: 0.54.5의 `bddeco/item041` 뒤 레이어 `.svg`가 PNG)은 카탈로그 쪽에서 고친 json을 받아 새 버전으로 불러온다.
- 서버를 시작할 때 남은 `.incoming-*`(불러오다 서버가 멈춘 것)를 지운다. 터미널에서 불러오는 중에 서버를 켜면 그 불러오기의 폴더도 지워진다. 내려받기가
  폴더를 다시 만들어도 먼저 받은 파일과 `master.json`이 없으므로 3단계 검사에서 실패하고, 목록에는 아무것도 들어가지 않는다. 다시 불러오면 된다.
- 같은 이름의 폴더가 있고 내용(`sourceSha`)이 다르면 `0.53.0-2`로 새로 만든다. 같은 내용이면 새로 만들지 않고 그 버전으로 바꾸자고 한다.

## 6. 예전 구조 옮기기 (이미 스튜디오를 쓰던 맥)

예전에는 모션 조각이 `catalog/rigged`, 점검이 `build/check_runs` · `build/check_cache` · `build/check_store` · `check_kept`에 있었다. 이 코드로 서버를 처음
켜면 한 번 `catalogs/0.52.5/`로 옮긴다(`catalog_store.migrate_legacy`). 그래서 이 맥은 「카탈로그 없음」을 거치지 않고 하던 작업을 이어 간다.

- 조건: `catalogs/`에 불러온 버전이 없고 `catalog/rigged/`가 있을 때. `AVATAR_CATALOG_DIR` 또는 `AVATAR_CATALOGS_DIR`가 정해져 있으면(시험) 하지 않는다.
- 순서: `catalogs/0.52.5/`를 시험 고정본(`tests/fixtures/catalog/`)을 복사해 만들고(`meta.json`에 `"legacy": true`), git의 설정 두 파일을 복사하고,
  `catalogs/current`를 0.52.5로 **먼저** 쓴 뒤 위 다섯 폴더를 그 안으로 옮긴다(`shutil.move`). 옮기고 나면 서버가 한 번 다시 실행한다.
- 옮기다 멈춰도 다음 시작에 이어서 옮긴다(`legacy: true`인 0.52.5가 있고 예전 자리가 남았을 때). 대상 자리에 이미 있는 것은 덮어쓰지 않는다. 예전 것을 그 자리에
  두고 어느 것인지 stderr에 적는다.
- 서버는 옮기기 전에 이미 같은 포트에서 돌고 있는 예전 스튜디오 서버를 먼저 멈춘다(`stop_earlier`: 그 서버가 작업을 쓰는 중이거나 카탈로그를 불러오는 중일 수 있다).
  포트를 다른 프로그램이 쓰고 있으면 멈추지 않고 종료한다.
- **이렇게 만든 0.52.5의 `sourceSha`**는 시험 고정본의 `catalog.json`(에셋 주소가 로컬 경로)에서 계산해서 서비스의 진짜 0.52.5 마스터와 다르다. 나중에 진짜 0.52.5
  마스터를 불러오면 「이미 불러온 버전」이 아니라 `0.52.5-2`가 새로 만들어진다. 옮긴 버전에는 `master.json`도 `art.json`도 없다(`art.json`이 없는 폴더는 이전 버전으로
  쓰일 때 그림 해시를 계산만 하고 그 폴더에 쓰지 않는다, 9절).

## 7. 시험과 도구

- `tests/fixtures/catalog/`(`catalog.json`, `assets/`, `viewer-data.js`)가 시험용 고정본(0.52.5)이다. `tests/conftest.py`가 모듈을 불러오기 전에
  `AVATAR_CATALOG_DIR`를 이 폴더로 정한다. 시험이 띄우는 서버 · 도구도 이 값을 물려받는다. 이 맥에 불러온 카탈로그가 무엇이든 시험은 같은 카탈로그로 돈다.
- `engine/scripts/fixtures.sh`도 `AVATAR_CATALOG_DIR`가 없으면 고정본을 쓴다. 엔진 기준 파일은 고정본에서 만든다.
- `AVATAR_CATALOGS_DIR`: `catalogs/` 대신 쓸 폴더. 불러오기 · 전환 · 옮기기를 시험할 때 시험마다 따로 만든 폴더를 준다.
- `AVATAR_CATALOG_FETCH_FROM=<카탈로그 폴더>`(시험 전용): 에셋을 내려받지 않고 그 폴더의 같은 경로 파일을 복사한다(`catalog_store.default_fetch`).
  브라우저 시험이 띄운 서버처럼 monkeypatch가 닿지 않는 곳에서 네트워크 없이 불러오기를 돌린다. 그 폴더에 없는 파일은 내려받기 실패와 같게 처리된다.
- 도구(`tools/outfit_check.py` 등)는 지금 버전의 카탈로그를 읽는다. 다른 카탈로그로 돌리려면 `AVATAR_CATALOG_DIR=<폴더>`를 준다. git worktree에는
  `catalogs/`가 없으므로 `AVATAR_CATALOG_DIR=tests/fixtures/catalog`를 준다.
- 2단계 시험: `tests/test_catalog_art.py`(해시 · 비교 · 조각 가져오기), `test_catalog_store.py`(불러오기의 `art.json` · `diff` · 가져오기, `reviewed.json`),
  `test_catalog_server.py` · `test_item_motion_server.py`(요약 개수, manifest의 `catalog`, 저장이 `reviewed.json`에 적힘, 이력의 `catalogVersion`),
  `test_viewer.py`(전환 확인 · 배지 · 거르기), `test_sets_viewer.py`(세트 카드). 모두 시험 고정본의 복사본으로 돈다.
- git에 들어가는 기준 파일을 만드는 도구는 `AVATAR_CATALOG_DIR`가 없으면 고정본을 쓴다(`tools/motion_graphics_reference.py`, `engine/scripts/fixtures.sh`).
  시험이 고정본으로 비교하기 때문이다. `tools/motion_layers.py`는 카탈로그를 읽지 않는다.

## 8. 고칠 때 지킬 것

- 카탈로그의 파일 경로를 새로 읽는 코드는 `catalog_store`에서 읽는다. `ROOT / "catalog" / ...`를 새로 쓰지 않는다.
- 버전마다 따로 둘 새 작업 폴더를 만들면 `catalog_store.WORK`(또는 `SETTINGS`)에 더한다. 예전 자리가 있었다면 `legacy_work()`와 `migrate_legacy`도 고친다.
- 불러오기 · 전환 · 지우기가 다른 버전 폴더의 파일을 바꾸면 안 된다. 불러오기는 `.incoming-*` 안에서만 쓰고 한 번에 넣는다.
- 카탈로그 파일의 경로는 호출할 때마다 `catalog_store`에서 읽는다. 작업 · 설정 경로는 import 때 정해지므로(3절) 전환은 서버 재시작으로만 한다.
- 불러오기가 쓰는 `art.json` · `meta.json`의 `diff` · 가져온 조각은 모두 `.incoming-*` 안에 쓴다. 이전 버전 폴더에서는 읽기만 한다(`art.json`이 없는 폴더도 쓰지 않는다).
- `reviewed.json`은 `catalog_store.reviewed` · `mark_reviewed`로만 읽고 쓴다(버전 폴더 안, 한 번에 바꿔 쓴다). 목록을 읽어 통째로 다시 쓰므로 부르는 쪽이
  `item_motion_lock`을 잡는다. 아이템 설정을 저장하는 길을 새로 만들면 설정을 쓴 뒤 그 락 안에서 `mark_item_reviewed`(`mark_reviewed`를 부르고 `OSError`는 로그에만 남김)를
  부르게 한다. 안 부르면 그림이 바뀐 아이템의 「다시 맞춰야 함」이 저장한 뒤에도 남는다.
- 그림 해시에 들어가는 것(`catalog_art.art_of`의 입력)을 바꾸면 `catalog_art.RECIPE`를 올린다. 올리지 않으면 전에 쓴 `art.json`의 해시와 새 해시를 비교해 모든 아이템이
  「그림 바뀜」으로 나온다. 올리면 `cached_art`가 `recipe`가 다른 `art.json`을 읽지 않고 그 폴더의 그림으로 다시 계산한다(그 폴더에는 쓰지 않는다). 이미 불러온 버전의
  `art.json`은 고치지 않는다.
- 폴더 이름과 `name`은 화면 · 경로에 쓰기 전에 `check_version`으로 목록에 있는 것만 받는다. 화면은 버전 이름을 `textContent`로만 넣는다.

## 9. 2단계: 이전 버전의 작업을 이어받고 바뀐 것을 보인다

새 버전을 불러올 때 장면이 이전 버전과 같으면 그림이 같은 아이템의 모션 조각을 가져오고, 무엇이 바뀌었는지 아이템 목록 · 편집 화면 · 이력 · 세트 카드에 보인다. 해시 · 비교 · 복사는
`pipeline/catalog_art.py`, 부르는 곳은 `catalog_store.load_master`, 서버는 `tools/studio_server.py`의 `loaded_diff` · `catalog_diff_info`, 화면은 `catalogs.js` ·
`items.js` · `itemedit.js` · `avatar.js`다.

### 그림 해시 (`catalog_art.art_of`, `art.json`)

`art.json`은 `{"recipe": 1, "context": 장면 해시, "items": {"슬롯/아이디": 그림 해시}}`다. `recipe`는 해시를 만든 방식의 번호(`catalog_art.RECIPE`)다.

- **아이템의 그림 해시**는 레이어(`layerKey`, `visibleWhen`, 레이어가 가리키는 에셋 파일의 **내용** sha256)와 `tags`, `group`, `palette`로 만든다. 에셋 경로(파일 이름)와
  가격 · 획득 방법(`monetization`)은 넣지 않는다. 파일 이름만 바뀐 아이템은 같은 그림이고, 내용이 바뀐 아이템은 다른 그림이다. 디스크에 없는 파일은 `missing`으로 해시한다.
- **장면 해시**(`context`)는 모든 아이템에 공통이다. 아이템의 조각은 「기본 몸 + 견본 얼굴 + 아이템」 장면에서 만들어지고, 만화 기호의 자리는 기준 조합
  (`catalog_scene.REFERENCE_SELECTION`)의 머리 상자에서 정해지기 때문이다. 기본 몸 레이어, `layerBands`, `layerVisibilityDefaults`, `colorBindings`, `rules`, 기준 조합
  아이템의 해시, 기준 조합에 없는 슬롯마다 기본 아이템의 아이디와 그 해시(기준 장면이 그 아이템도 입는다)를 해시한다. **장면 해시가 이전 버전과 다르면 조각을
  하나도 가져오지 않는다.**
- `art.json`은 불러올 때 한 번 쓴다. 없는 폴더(2단계 전에 불러온 버전, 예전 구조에서 옮긴 0.52.5)와 `recipe`가 지금 `RECIPE`와 다르거나 없는 폴더는 `catalog_art.cached_art`가
  그때그때 계산하고 그 폴더에는 쓰지 않는다. 다른 방식으로 만든 해시끼리 비교하면 모든 아이템이 「그림 바뀜」으로 나오기 때문이다.

### 불러올 때 (`catalog_store.load_master`)

지금 버전(이전 버전)이 있고 그 폴더의 그림을 읽을 수 있으면, 새 폴더(`.incoming-*`) 안에서 다음을 한다.

1. 이전 버전과 비교해 `meta.json`에 `"diff": {"from", "added", "removed", "changed", "carried", "sameBase", "pending"}`를 쓴다. `from`은 이전 버전의 폴더 이름, `added` ·
   `removed` · `changed`는 `슬롯/아이디` 목록(`changed`는 그림 해시가 다른 것), `carried`는 가져온 조각의 매니페스트 키, `sameBase`는 장면 해시가 같은지다.
   `pending`은 이전 버전이 설정을 다시 맞추라고 했는데 디자이너가 저장하지 않은 아이템이다(아래 「신규 · 다시 맞춰야 함」 절). 이전 버전의 `diff`에서 `changed`와 `pending`을 합치고,
   그 버전의 `reviewed.json`에 있는 것과 새 카탈로그에 없는 것, 새 `changed`에 있는 것(그쪽으로 표시된다)을 빼서 정렬한 목록이다. 이전 버전의 `reviewed.json`은 읽기만 한다.
2. `catalog_art.carry_rigged`가 이전 버전의 `rigged/<슬롯>/<아이템>/`을 새 폴더로 복사한다.
   - 가져온다: 그림 해시가 같은 아이템, 그리고 장면 해시가 같으면 기본 몸(`base/-`)의 조각.
   - 가져오지 않는다: 장면 해시가 다르면 전부, 이전 매니페스트의 `format`이 지금 저장소 형식(`catalog_rig.FORMAT`)보다 낮거나 숫자가 아니면 전부(새 버전의 저장소는 그런
     매니페스트를 빈 것으로 읽고 첫 생성에서 가져온 파일을 지우기 때문이다. `load_master`가 `min_format`으로 형식을 넘긴다), 매니페스트에 `error`가 있는 항목, 폴더가 없는 항목.
   - 가져온 매니페스트는 이전 버전의 `format`과 조각마다의 `motionHash`를 그대로 가진다. 그 뒤 바뀐 모션의 조각은 낡은 것으로 보인다(10절).
   - 조각은 매니페스트 키 단위로 비교한다. 얼굴 색 변형은 원본 아이템의 키 아래에 저장되므로(`catalog_rig.shared_rigs`) 원본의 그림이 같으면 함께 오고, 새 버전에서 원본이 없어졌으면 오지 않는다.
   - 새 `rigged/manifest.json`은 이전 것에서 가져온 항목만 남긴 것이다. 공유 트랙(`rigged/_tracks`)도 복사한다. 가져온 것이 없으면 둘 다 쓰지 않는다.
3. 전환 확인(4절)의 개수는 `diff`에서 센다(`loaded_diff`). 목록은 `meta.json`에만 있다.

### 신규 · 다시 맞춰야 함 (`GET /api/manifest`의 `catalog`)

`catalog`는 `{"name", "from", "added", "changed", "realign": {"슬롯/아이디": 이유}}`이고, 지금 버전의 `meta.json`의 `diff`에서 읽는다(`catalog_diff_info`). 요청마다 읽는다.
`name`은 지금 버전의 폴더 이름(없으면 `None`)이고, 버전 폴더가 아닌 곳(시험 고정본)이나 `diff`가 없는 버전은 나머지가 모두 비어 있다.

- `realign`은 `changed`와 `pending`에 있는 아이템 중 설정이 있고(악세사리 · 바디템은 `accessory_parts.json`, 헤어는 `hair_motion.json`) 이 버전에서 아직 설정을 저장하지 않은 아이템이다.
  이유는 설정이 새 그림과 맞지 않으면(`accessories.errors`) 「설정이 그림과 맞지 않습니다」, 아니면 「그림이 바뀌었습니다. 움직임을 확인해 주세요」다. 헤어는 설정이 요소 이름을
  갖지 않아 늘 둘째 문구(「그림이 바뀌었습니다. 움직임을 확인해 주세요」)다.
- `pending`이 필요한 경우: 0.52.5에서 0.53.0으로 불러올 때 아이템 X의 그림이 바뀌어 X가 `changed`에 들어갔는데, 디자이너가 0.53.0에서 X를 저장하지 않고 0.54.0을 불러왔다.
  0.54.0의 X는 0.53.0과 같은 그림이라 0.54.0의 `changed`에 없지만, X의 설정은 아직 0.52.5의 그림에 맞춘 것이다. 그래서 0.54.0의 `diff.pending`에 X가 들어가 `realign`에 남는다.
  0.53.0에서 X를 저장했으면(`reviewed.json`에 있으면) 넘어가지 않는다. 확인 창의 개수(`loaded_diff`)에는 `pending`을 더하지 않는다.
- 설정을 저장하면(`item_motion_save`, `hair_motion_save`, 「삭제」로 설정을 비우는 것 포함) `catalog_store.mark_reviewed`가 그 아이템을 `reviewed.json`에 적고, 그 아이템은 `realign`에서 빠진다.
  `reviewed.json`은 버전 폴더 안에 있어 다른 버전에는 영향이 없다. 표시를 쓰지 못해도(디스크 오류) 설정 저장과 다시 생성은 그대로 끝나고, 오류는 서버 로그에만 남는다
  (`mark_item_reviewed`). 그 아이템은 다음 저장까지 「다시 맞춰야 함」으로 남는다.
- 아이템 탭의 헤어 · 악세사리 · 바디템 칸(`avatar.js`, `items.js`의 `itemsBadges`)에 「신규」(`added`)와 「다시 맞춰야 함」(`realign`, 이유는 배지의 title) 배지가 붙는다. 신규가 하나라도 있으면 거르기에 「신규」 단추가 생긴다.
  편집 화면을 열면 오른쪽 단의 아이템 아래에 「다시 맞춰야 함」과 이유가 나온다.

### 아이템 편집 이력 (`itemedit.js`)

아이템 버전 히스토리(`build/item_drafts`)의 기록에 만든 때의 카탈로그 버전 이름을 `catalogVersion`으로 적는다(`keep_item_draft`). 지금 버전이 아닌 버전에서 만든 기록은
이력 목록 줄 끝에 ` · {버전}에서 만든 버전`이 붙고, 그 기록을 열면 「{버전}에서 만든 버전입니다. 지금 카탈로그의 그림과 다를 수 있습니다」가 토스트로 뜬다. 2단계 전에 남긴 기록은 `catalogVersion`이 없어 표시하지 않는다.

### 세트 (`avatar.js`)

저장한 세트 카드에 지금 버전에 없는 아이템(슬롯이 없는 것 포함)의 개수가 「없는 아이템 n개」로 뜬다. 마우스를 올리면 목록이 보인다. 세트 파일(`sets/`)은 바꾸지 않는다.
세트를 불러오면 없는 것을 빼고 입히고 토스트에 「카탈로그에 없는 항목 n개 제외」를 붙인다(2단계 전과 같다).

### 레이어 이름이 바뀐 카탈로그 (0.54)

0.54.9는 레이어 이름 열 개를 더하고 옛 아이템 일부를 새 레이어로 옮겼다. 모르는 레이어 이름은 모양으로 짐작해서 장갑이 한 손에만 붙고 신발이 손에 든 것으로 잡힌다.
그래서 카탈로그에 새 레이어 이름이 생기면 아래 자리에 더한다.

| 새 레이어 | 무엇 | 더한 곳 |
|---|---|---|
| `top_front` · `top_back` · `bottom_front` · `shoes_front` | 의상의 앞뒤 순서만 다름 | `catalog_scene.LAYER_ROLES` |
| `beard_back` · `beard_rear` · `faceitem_front` | 얼굴에 붙는 것 | `LAYER_ROLES`, `auto_rig.FEATURE_LAYERS` |
| `deco_hair` · `back_deco_hair` | 옆머리 · 모자를 쓰면 대신 보이는 뒷머리(태그 `show:back_deco`) | `LAYER_ROLES`, `auto_rig.HEAD_PARTS` · `TURN_BONES`, `hair_motion.PARTS` |
| `bddeco` · `rear_bditem` | 손에 드는 것 · 등에 메는 것 | `catalog_scene.HAND_ITEM_KEYS` |

- `front_bddeco`는 430에서 870으로 올라가 모자 · 얼굴 아이템보다 앞이다. 손에 든 것은 그 위치를 그대로 쓰고, 팔 사본은 원래 층을 벗어나지 않는다(`catalog_rig.arm_front_band`).
- 아이템 모션 설정의 `layer`(비눗방울 · 반짝임 등이 그려질 레이어)는 불러올 때 그 아이템의 새 레이어 이름으로 바꾼다(`catalog_store.follow_layers`, 레이어가 하나인 아이템만).

## 10. 남은 것과 알려진 한계

계획한 2단계 항목(그림 해시로 조각 가져오기, 차이 요약, 「신규」 · 「다시 맞춰야 함」, 이력 · 세트 표시)은 모두 있다. 아직 없는 것은 없다. 알려진 한계:

- 「신규」 거르기 단추는 탭마다가 아니라 카탈로그 전체의 신규로 생긴다. 신규가 다른 탭에만 있어도 단추가 보이고, 이 탭에서는 빈 목록이 나온다. 거르기 상태(`itemsFilter`)는 탭끼리 공유한다(「모션 있음」과 같다).
- 「다시 맞춰야 함」은 `/api/manifest`를 읽을 때마다 계산한다(`realign_reasons`). `changed`와 `pending`이 비어 있으면 읽지 않는다. 있으면 `reviewed.json`과 설정 파일 두 개를 읽고, 설정이 있고 아직
  저장하지 않은 아이템이 남아 있는 동안은 카탈로그를 읽어 설정도 검사한다. 모두 저장하면 설정 검사는 없어지고, 작은 파일 읽기(`meta.json` · `reviewed.json` · 설정 두 개)만 요청마다 남는다.
- 그림 해시는 그림(에셋 내용, 레이어 키 · 보이는 조건, 태그, 그룹, 팔레트)만 본다. `catalog/fixes.json`(`fixes` · `heldWhole` · `coversEyes`)을 고쳐도 해시도, 조각 저장소가 낡았는지 보는 기준도
  바뀌지 않는다. 그래서 가져온 조각은 이전 버전에서 만든 그대로 온다. 그런 아이템은 스튜디오에서 다시 생성한다.
- 파이프라인 코드를 고친 효과는 조각 저장소 자신의 낡음 판정을 따른다. 가져온 매니페스트는 이전 버전의 `format`과 조각마다의 `motionHash`를 그대로 가진다. 저장소 `FORMAT`이 올랐으면
  아무것도 가져오지 않고(9절), 모션이 바뀌었으면 그 모션의 조각이 낡은 것으로 보여 다시 만든다.
- 해시가 같아도 조각을 가져오지 못하는 경우가 있다: 장면 해시가 다를 때(기본 몸 · 얼굴, 기준 조합 아이템, `layerBands` · `layerVisibilityDefaults` · `colorBindings`, 규칙이 바뀜) 전부, 이전 버전의 매니페스트가 없거나 읽을 수 없거나 형식이 지금보다 낮을 때, 그 아이템의 조각이 `error`이거나 폴더가 없을 때. 가져오지 못한 조각은 스튜디오에서 다시 생성한다.
