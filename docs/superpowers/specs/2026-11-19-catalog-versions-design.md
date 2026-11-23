# 카탈로그 버전별 작업 공간 설계

2026-11-19 · 상태: 사용자 확인 대기

## 1. 목적

- 스튜디오를 각자 맥에서 처음 열면 카탈로그가 **없는 상태**에서 시작하고, 맥에 있는 마스터 카탈로그 json을 불러와 쓴다.
- 서비스에 새 카탈로그 버전이 나오면 스튜디오에서 불러와 **갱신**한다.
- 불러오기는 기존 작업과 **섞이지 않는다**(덮어쓰지 않는다). 예전에 불러온 **어느 버전으로든 돌아갈 수 있다**.
- 작업은 각자 맥에서 한다(로컬 위주). git 충돌은 고려하지 않는다.

## 2. 목표 · 목표 아님

목표
- 카탈로그 없음 상태, 불러오기, 버전 목록 · 전환, 버전 지우기.
- 버전마다 독립된 작업 공간: 카탈로그, 모션 조각, 아이템 모션 설정, 점검 기록이 버전 폴더 안에 있다.
- 새 버전은 지금 버전의 작업을 복사해 시작한다(이전 버전 폴더는 바뀌지 않는다).

목표 아님
- 팀 사이의 설정 공유 · 충돌 해결, 팀 기준 버전.
- 버전 사이에 작업을 합치는 기능(0.53.0에서 고친 것을 0.52.5로 옮기기).
- 서비스에서 카탈로그를 자동으로 받아 오기(사용자가 json 파일을 고른다).

실패로 볼 것
- 불러오기나 전환이 다른 버전 폴더의 파일을 하나라도 바꾸는 것.
- 불러오기가 중간에 실패했는데 반쯤 만든 버전이 목록에 남는 것.
- 버전을 바꿨는데 서버의 일부(조각 저장소, 설정)가 예전 버전을 읽는 것.

## 3. 사용자가 보는 것

상단 카탈로그 줄(지금 「카탈로그 0.52.5 · 슬롯 27개 · 아이템 522개」, `#meta`):
- 카탈로그가 없으면 「카탈로그 없음」과 「카탈로그 불러오기」 단추.
- 있으면 지금 줄 옆에 「카탈로그 ▾」 메뉴: 불러온 버전 목록(지금 것 표시, 불러온 날짜), 「다른 카탈로그 불러오기」, 버전마다 「지우기」.

불러오기
1. 파일을 고른다(.json). 페이지가 읽어 서버에 보낸다.
2. 서버가 검사한다: JSON 객체, `version` · `slots` · `tabs`가 있음, 크기 상한(10MB), 에셋 주소는 https이고 `fetch_catalog.py`가 받는 호스트만.
3. 확인 창: 「0.53.0을 불러옵니다 · 슬롯 27 · 아이템 534 · 에셋을 내려받습니다(지금 버전의 작업을 복사해 시작합니다)」.
   같은 내용의 버전이 이미 있으면 「이미 불러온 버전입니다. 그 버전으로 바꿀까요?」.
4. 작업 큐에서 에셋을 받고 `viewer-data.js`를 만든다. 진행은 기존 작업 막대에 보인다.
5. 끝나면 그 버전으로 바꾸고 페이지를 새로 읽는다.

전환: 목록에서 다른 버전을 고르면 확인 후 바꾸고 페이지를 새로 읽는다. 생성 · 점검 · 만들기 작업이 도는 중이면 막는다(「작업이 끝나면 바꿀 수 있습니다」).

지우기: 지금 쓰는 버전은 지울 수 없다. 다른 버전은 확인(「0.52.5와 그 버전에서 한 모션 작업이 지워집니다」) 후 지운다.

카탈로그가 없을 때 탭: 편집 · 세트 · 모션 탭 등은 「먼저 카탈로그를 불러오세요」 안내와 불러오기 단추만 보인다. 카탈로그와 상관없는 탭(채팅 설정, 패키지 안내 등)은 기존처럼 열리되, 카탈로그가 필요한 동작은 같은 안내를 보인다.

## 4. 저장 구조

```
catalogs/                      (git 제외)
  current                      지금 버전 폴더의 이름 한 줄
  0.52.5/
    meta.json                  {"version", "name", "loadedAt", "sourceSha" (불러온 json 내용의 해시), "from" (복사해 온 버전)}
    master.json                불러온 json 원본
    catalog.json, assets/      fetch_catalog.py의 결과(지금 catalog/ 아래와 같은 모양)
    viewer-data.js             build_catalog_viewer.py의 결과
    rigged/                    모션 조각 저장소(지금 catalog/rigged)
    accessory_parts.json       이 버전의 아이템 모션 설정
    hair_motion.json           이 버전의 헤어 설정
    check_runs/, check_cache/, check_kept/   점검 기록 · 캐시 · 보관
  0.53.0/ ...
```

- 폴더 이름은 카탈로그의 `version`(영숫자 · `.` · `_` · `-`만, 32자까지, 그 밖의 글자는 `_`). 같은 이름이 있고 `sourceSha`가 다르면 `0.53.0-2`, `-3` …
- 불러오기는 `catalogs/.incoming-<임의>/`에 만들고, 다 되면 이름을 바꿔 넣는다(한 번에). 실패하면 그 임시 폴더만 지운다. 서버가 켜질 때 남은 `.incoming-*`는 지운다.

버전과 상관없이 하나로 두는 것(지금 자리 그대로)
- 디자이너 모션 `user_motions/`, 아바타 모션 시안 `build/motion_drafts`, 가져온 Lottie `build/motion_imports`.
- 아이템 버전 히스토리 `build/item_drafts`: 앞으로 쓰는 기록에 `catalogVersion`(폴더 이름)을 적는다. 다른 버전에서 만든 기록을 열면 「0.52.5에서 만든 버전입니다」를 보인다.
- 저장한 세트 `sets/`: 지금 카탈로그에 없는 아이템은 빈칸(필수 칸이면 기본값)으로 그리고 세트에 「없는 아이템 n개」를 표시한다.
- 카탈로그 설정 파일 `catalog/fixes.json`, `check_combos.json`, `motion_types.json`, `special_limbs.json`, `body_rigs.json`, `check_ignores.json`, `check_fixed.json` 등: 지금처럼 git에 둔다. 지금 카탈로그에 없는 아이템을 가리키는 항목은 건너뛴다.

git에 남는 것
- 지금의 `catalog/catalog.json`, `catalog/assets/`, `catalog/viewer-data.js`는 `tests/fixtures/catalog/`로 옮겨 **시험용 고정본**이 된다(0.52.5).
- `catalog/accessory_parts.json`, `catalog/hair_motion.json`은 그대로 git에 남아 (1) 시험의 설정, (2) 맥에서 처음 불러올 때의 시작 설정이 된다.

## 5. 경로를 한 곳에서 정하기

새 모듈 `pipeline/catalog_store.py`가 지금 버전 폴더와 그 안의 경로를 정한다. 다른 모듈은 고정 경로(`ROOT / "catalog" / ...`) 대신 이 모듈에서 읽는다.

- `AVATAR_CATALOG_DIR`(환경 변수)가 있으면 그 폴더가 지금 버전 폴더다(시험 · 엔진 기준 파일 · 도구가 고정본을 쓰게).
- 없으면 `catalogs/current`가 가리키는 폴더. 없으면 「카탈로그 없음」(`active() is None`).
- 경로: `catalog_json`, `assets`, `viewer_data`, `rigged`, `accessory_parts`, `hair_motion`, `check_runs`, `check_cache`, `check_kept`.
- 기존 환경 변수(`AVATAR_RIGGED_DIR`, `AVATAR_ACCESSORY_PARTS`, `AVATAR_HAIR_MOTION`, `AVATAR_CHECK_*`)는 그대로 먼저 쓴다(시험이 쓰는 중).

바꿔야 하는 곳(조사한 목록): `catalog_model`(CATALOG_DIR, Catalog 기본 경로), `catalog_rig`(RIGGED), `accessories`(ACCESSORY_PARTS), `hair_motion`(HAIR_MOTION), `checks`(CACHE), `catalog_scene`, `engine_bundle`, `rig_package`, `tools/studio_server.py`(CATALOG_DIR, 정적 파일, 매니페스트 캐시), `tools/check_all.py`(RUNS, KEPT, STORE), `tools/joint_split/server.py`(viewer-data.js), `tools/build_catalog_viewer.py` · `fetch_catalog.py`(출력 폴더 인자), 그 밖에 `Catalog()`를 쓰는 도구(`outfit_check`, `outfit_regions`, `outfit_frames`, `face_sheet`, `face_distance`, `arm_front_check`, `motion_graphics_reference`).

**전환은 서버를 다시 시작해서 한다.** 위 모듈들은 경로를 불러올 때(import) 정해 두고, 서버는 리그 · 연기 상태를 메모리에 들고 있다. 전환 · 불러오기가 끝나면 서버가 `catalogs/current`를 쓰고 자기 자신을 같은 인자로 다시 실행한다(`os.execv`). 페이지는 서버가 돌아오기를 기다렸다가 새로 읽는다. 그래서 모든 경로가 한 번에 새 버전을 읽고, 일부만 예전 버전을 읽는 일이 없다.

정적 파일: 서버의 `/viewer-data.js`는 지금 버전 폴더의 파일을 준다. 카탈로그가 없으면 `window.AVATAR_CATALOG = null; window.AVATAR_FILES = {};`처럼 빈 값을 준다. 페이지는 이 값이 없으면 카탈로그 없음 화면을 그린다. `file://`로 연 페이지(서버 없음)는 지금처럼 `catalog/viewer-data.js`를 읽지 못하면 카탈로그 없음 화면이다.

## 6. 작업 이어받기 (새 버전을 불러올 때)

1단계(최소)
- 지금 버전이 있으면 `accessory_parts.json`, `hair_motion.json`을 새 폴더로 복사한다. 없으면(처음) git의 `catalog/` 것을 복사한다.
- 모션 조각은 복사하지 않는다(새 버전에서 생성 필요).

2단계
- 아이템마다 「그림 해시」 = 그 아이템의 카탈로그 항목(레이어 · 밴드 · 보이기 규칙 · 색 연결)과 에셋 파일 내용의 해시. 이전 버전과 같으면 그 아이템의 모션 조각(`rigged/<slot>/<item>/`)과 매니페스트 항목을 복사한다. 다르면 「생성 필요」.
  - 만든 그대로의 해시 정의는 `docs/catalog-versions.md` 9절에 있다. 이 항목과 다르다: 아이템의 해시는 레이어(`layerKey` · `visibleWhen` · 에셋 파일 내용)와 `tags` · `group` · `palette`이고, `layerBands` · `colorBindings`는 아이템이 아니라 모든 아이템에 공통인 장면 해시에 들어간다.
- 확인 창에 이전 버전과의 차이: 「아이템 추가 12 · 삭제 2 · 그림 바뀜 30」.
  - 차이는 에셋을 받은 뒤 전환 전에 보인다(2026-11-23 사용자 결정). 처음 불러올 때(카탈로그 없음 화면)는 묻지 않고 바로 바꾼다.
- 그림이 바뀐 아이템 중 설정이 맞지 않는 것(`accessories.errors`의 「no element」)과, 설정이 있는데 그림이 바뀐 것은 목록 · 하단 바에 「다시 맞춰야 함」 표시.
- 이전 버전에 없던 아이템에 「신규」 표시, 거르기에 「신규」.
- 아이템 버전 히스토리의 `catalogVersion` 경고, 세트의 「없는 아이템」 표시.

## 6.1 지금 맥의 작업 옮기기 (한 번)

이미 스튜디오를 쓰던 맥(지금 구조: `catalog/rigged/`, `build/check_*`, `check_kept/`)은 바뀐 코드로 처음 켤 때 한 번 옮긴다(만드는 사람의 판단).
`catalogs/`가 없고 `catalog/rigged/`가 있으면, 시험 고정본(0.52.5)을 복사해 `catalogs/0.52.5/`를 만들고, `catalog/rigged/` · 점검 기록 · 캐시 ·
보관을 그 안으로 옮기고, git의 설정 두 파일을 복사한 뒤 `current`를 0.52.5로 둔다. 그래서 지금 맥은 카탈로그 없음 상태를 거치지 않고 하던
작업을 그대로 이어 간다. 옮긴 뒤 원래 자리는 비운다(옮기기이므로 지우기가 아니다).

## 7. 서버 엔드포인트

- `GET /api/catalogs` → `{"current", "versions": [{"name", "version", "loadedAt", "items", "slots", "size"}]}`
- `POST /api/catalogs/load` `{"master": <json 객체>}` → 검사 후 작업(`action: "catalog"`)을 큐에 올리고 `{"job", "name", "same"?}`. 같은 내용이 이미 있으면 작업 없이 `{"same": name}`.
- `POST /api/catalogs/switch` `{"name"}` → 작업이 돌고 있으면 409. `current`를 쓰고 `{"restarting": true}`를 보낸 뒤 서버를 다시 실행한다.
- `POST /api/catalogs/delete` `{"name"}` → 지금 버전이면 400. 아니면 그 폴더를 지운다.
- 모두 모션 만들기 엔드포인트처럼 다른 사이트의 요청을 받지 않는다(`Origin` 403, JSON 아닌 POST 415). 이름은 목록에 있는 것만 받는다(경로 문자 거절).
- 카탈로그가 없을 때 카탈로그가 필요한 엔드포인트는 409 「카탈로그를 먼저 불러오세요」.

## 8. 시험

- `tests/conftest.py`가 모든 모듈을 불러오기 전에 `AVATAR_CATALOG_DIR=tests/fixtures/catalog`을 정한다. 지금 시험은 그대로 고정본(0.52.5)으로 돈다.
- 새 시험: 경로 정하기(환경 변수, current, 없음), 불러오기(검사 · 이름 · 같은 내용 · 실패 시 임시 폴더 정리 · 다른 버전 폴더 바뀌지 않음), 전환(작업 중 409), 지우기, 카탈로그 없음의 페이지 · 서버 동작, 엔드포인트 보안.
- 에셋 내려받기는 시험에서 네트워크를 쓰지 않는다: 받는 함수를 바꿔 끼워 고정본의 파일을 복사한다.
- 엔진 기준 파일(`engine/scripts/fixtures.sh`)도 고정본을 쓴다.

## 9. 방식 비교 (정한 것)

| 방식 | 내용 | 결정 |
|---|---|---|
| A. git에서 빼고 한 폴더에 덮어쓰기 | 처음 없음은 되지만 되돌리기가 직전 하나뿐, 다운그레이드 때 새 설정이 옛 그림에 씌워짐 | 뺌 |
| B. git에 두고 메뉴로 덮어쓰기 | 처음 없음 상태가 안 생김 | 뺌 |
| C. 버전마다 독립 작업 공간 (이 문서) | 섞이지 않고 어느 버전으로든 돌아감. 버전 사이 작업은 갈라짐 | **사용자가 고름** |

## 10. 남겨 둔 판단 (만드는 사람이 정해도 되는 것)

- 메뉴의 모양 · 문구 세부, 진행 막대 문구.
- 버전 폴더 크기 표시 방법.
- 서버 재시작 뒤 페이지가 기다리는 방식(짧은 간격으로 `/api/catalogs`를 물어봄).

## 11. 단계

- 1단계: `catalog_store`와 경로 바꾸기, 시험 고정본 옮기기, 카탈로그 없음 상태(페이지 · 서버), 불러오기 · 목록 · 전환(재시작) · 지우기, 설정 복사.
- 2단계: 그림 해시로 조각 복사, 차이 요약, 「다시 맞춰야 함」 · 「신규」 표시, 히스토리 · 세트 표시.
