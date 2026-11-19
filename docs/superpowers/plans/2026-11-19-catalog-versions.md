# 카탈로그 버전별 작업 공간 (1단계) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 카탈로그를 맥마다 `catalogs/<버전>/`에 불러와 쓰고(처음엔 없음), 불러온 버전 사이를 오가며, 지금 구조의 작업은 한 번 옮긴다.

**Architecture:** 새 모듈 `pipeline/catalog_store.py`가 「지금 버전 폴더」와 그 안의 경로를 정하고, 모든 모듈은 고정 경로 대신 이것을 읽는다. 불러오기는 임시 폴더에서 다 만든 뒤 이름을 바꿔 넣고, 전환은 `catalogs/current`를 쓰고 서버를 다시 실행한다(`os.execv`). 페이지는 `studio/boot.js`가 카탈로그가 있을 때만 스튜디오 스크립트를 싣고, 없으면 불러오기 화면을 그린다.

**Tech Stack:** Python 3 표준 라이브러리(서버 · 파이프라인), 바닐라 JS(페이지), pytest, node vm 샌드박스와 puppeteer(페이지 시험).

**Spec:** `docs/superpowers/specs/2026-11-19-catalog-versions-design.md` (이 계획은 그 11절의 1단계. 2단계 — 그림 해시로 조각 복사, 차이 요약, 「다시 맞춰야 함」 · 「신규」, 히스토리 · 세트 표시 — 는 1단계가 들어간 뒤 따로 계획한다)

## Global Constraints

- 불러오기 · 전환은 다른 버전 폴더의 파일을 하나도 바꾸지 않는다. 실패한 불러오기는 목록에 아무것도 남기지 않는다.
- 폴더 이름: 카탈로그 `version`에서 영숫자 · `.` · `_` · `-` 외의 글자는 `_`, 32자까지, 빈 이름은 `catalog`. 같은 이름이 있고 내용 해시가 다르면 `-2`, `-3` …
- 불러오는 json: JSON 객체, `version`(문자열) · `slots`(객체) · `tabs`(배열) 필수, 10MB(10,000,000바이트)까지. 에셋은 `fetch_catalog.py`의 규칙(https, S3 `.amazonaws.com` 또는 `AVATAR_ASSET_BASE_URL`의 호스트, `local_path`의 경로 검사)으로만 받는다. 받지 못한 에셋이 하나라도 있으면 불러오기는 실패한다(목록과 함께).
- 새 엔드포인트는 모션 만들기 엔드포인트와 같은 보호: 이 서버가 아닌 `Origin`은 403, JSON 아닌 POST는 415(`MOTION_POSTS`에 경로를 더한다).
- 카탈로그가 없을 때 카탈로그가 필요한 API는 409 「카탈로그를 먼저 불러오세요」.
- 기존 환경 변수(`AVATAR_RIGGED_DIR`, `AVATAR_ACCESSORY_PARTS`, `AVATAR_HAIR_MOTION`, `AVATAR_CHECK_CACHE`, `AVATAR_CHECK_RUNS`, `AVATAR_CHECK_KEPT`, `AVATAR_CHECK_STORE`)는 지금처럼 먼저 쓴다.
- 코드 스타일 · 주석 · 커밋 제목은 저장소 관례(영어 문장으로 바뀐 동작, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`). 사용자 글은 한국어.
- 시험은 네트워크를 쓰지 않는다.

## Review Focus

1. 불러오기 도중 서버가 꺼짐 → 다음에 켤 때 `catalogs/.incoming-*`가 지워지고 목록에 없다. (Task 3의 `test_leftover_incoming_is_cleared`)
2. 에셋 주소가 S3가 아니거나 경로에 `..`가 든 json → 받기 전에 거절, 폴더가 생기지 않는다. (Task 3의 `test_a_master_with_a_bad_asset_url_is_refused`)
3. 생성 · 점검 · 만들기 작업이 도는 중에 전환 · 지우기 → 409, 아무것도 바뀌지 않는다. (Task 4의 `test_switch_and_delete_wait_for_jobs`)
4. 전환 뒤 서버가 다시 켜지기 전에 페이지가 새로 읽힘 → 페이지는 `/api/catalogs`의 `current`가 바뀐 것을 본 뒤에 새로 읽는다. (Task 5의 `catalog-switch` 시나리오)
5. 지금 쓰는 버전 지우기 · 목록에 없는 이름(`../x`) 전환 → 400, 파일 그대로. (Task 4의 `test_names_outside_the_list_are_refused`)

---

## 파일 구조

| 파일 | 책임 |
|---|---|
| `pipeline/catalog_store.py` (새) | 지금 버전 폴더와 경로, 버전 목록 · 이름 · 메타, 불러오기(임시 폴더 → 넣기), 전환 기록, 지우기, 예전 구조 옮기기, CLI |
| `tools/fetch_catalog.py` | `download_catalog(master, out, base_url, progress, fetch_fn)`를 `main`에서 떼어 냄 |
| `tools/build_catalog_viewer.py` | `build(base, fixes, vendor)`를 `main`에서 떼어 냄(설정 파일 · vendor 위치를 인자로) |
| `pipeline/catalog_model.py`, `catalog_rig.py`, `accessories.py`, `hair_motion.py`, `checks.py`, `tools/check_all.py`, `tools/joint_split/server.py` | 고정 경로 대신 `catalog_store` |
| `tools/studio_server.py` | `/api/catalogs*`, 작업 `catalog`, 재시작, 409, `/viewer-data.js` · `/assets/` 경로, 시작 때 옮기기 |
| `catalog/studio/boot.js` (새) | 스튜디오 스크립트 순서와 싣기, 카탈로그 없음 화면 |
| `catalog/studio/catalogs.js` (새) | 카탈로그 메뉴(목록 · 불러오기 · 전환 · 지우기), 재시작 기다리기 |
| `catalog/viewer.html` | 스크립트 태그를 `viewer-data.js` + `studio/boot.js`로, `#meta` 옆 메뉴 자리 |
| `tests/fixtures/catalog/` (옮김) | 지금의 `catalog/catalog.json`, `catalog/assets/`, `catalog/viewer-data.js` (시험 고정본 0.52.5) |
| `tests/conftest.py` | `AVATAR_CATALOG_DIR`, 시험용 조각 저장소 |
| `fetch_catalog.sh`, `CLAUDE.md`, `docs/catalog-versions.md` (새) | 사용법 · 규칙 |

---

### Task 1: `catalog_store` — 지금 버전 폴더와 경로

**Files:**
- Create: `pipeline/catalog_store.py`
- Test: `tests/test_catalog_store.py`

**Interfaces:**
- Produces:
  - `ROOT: Path`, `CATALOGS: Path` (= `AVATAR_CATALOGS_DIR` 또는 `ROOT/"catalogs"`), `SEED: Path` (= `ROOT/"catalog"`: git의 설정 · 시작 설정)
  - `class NoCatalog(ValueError)` — 문구 `"카탈로그를 먼저 불러오세요"`
  - `active() -> Path | None` — `AVATAR_CATALOG_DIR`이 있으면 그 폴더, 없으면 `CATALOGS/"current"`가 가리키는 폴더(있을 때), 아니면 None
  - `active_name() -> str | None` — 버전 폴더면 그 이름, `AVATAR_CATALOG_DIR`이면 그 폴더 이름, 없으면 None
  - `require() -> Path` — `active()` 또는 `NoCatalog`
  - `is_version(path) -> bool` — `meta.json`이 있는 폴더
  - `catalog_json() -> Path`, `viewer_data() -> Path`, `assets() -> Path` — `require()` 아래
  - `settings_path(name) -> Path` — `name` ∈ {`"accessory_parts.json"`, `"hair_motion.json"`}: 지금 폴더가 버전 폴더면 그 안, 아니면 `SEED/name`
  - `work_path(name, legacy) -> Path` — `name` ∈ {`"rigged"`, `"check_runs"`, `"check_cache"`, `"check_kept"`, `"check_store"`}: 버전 폴더면 그 안, 아니면 `legacy`(지금의 경로)
  - `folder_name(version: str, taken: set[str]) -> str` — Global Constraints의 규칙
  - `versions() -> list[dict]` — 버전 폴더마다 `meta.json` + `{"name"}`, `loadedAt` 내림차순
  - `set_current(name) -> None` — `CATALOGS/"current"`에 이름 한 줄(임시 파일 → 이름 바꾸기)

- [ ] **Step 1: 시험 작성** — `tests/test_catalog_store.py`
  - `test_the_env_folder_wins(tmp_path, monkeypatch)`: `AVATAR_CATALOG_DIR=tmp/a` → `active() == tmp/a`, `active_name() == "a"`.
  - `test_current_points_at_a_version(tmp_path, monkeypatch)`: env 없음, `AVATAR_CATALOGS_DIR=tmp`, `tmp/0.53.0/meta.json`, `tmp/current`에 `"0.53.0\n"` → `active() == tmp/"0.53.0"`, `settings_path("hair_motion.json") == tmp/"0.53.0"/"hair_motion.json"`, `work_path("rigged", Path("x")) == tmp/"0.53.0"/"rigged"`.
  - `test_no_catalog(tmp_path, monkeypatch)`: 빈 `tmp` → `active() is None`, `pytest.raises(NoCatalog)`로 `catalog_json()`, 문구 `"카탈로그를 먼저 불러오세요"`.
  - `test_a_current_naming_a_missing_folder_is_no_catalog`: `current`에 없는 이름 → `active() is None`.
  - `test_a_plain_folder_keeps_the_seed_settings`: env 폴더에 `meta.json` 없음 → `settings_path("accessory_parts.json") == SEED/"accessory_parts.json"`, `work_path("rigged", L) == L`.
  - `test_folder_names`: `folder_name("0.53.0", set()) == "0.53.0"`, `folder_name("0.53.0", {"0.53.0"}) == "0.53.0-2"`, `folder_name("0.53.0", {"0.53.0", "0.53.0-2"}) == "0.53.0-3"`, `folder_name("a/../b c", set()) == "a_.._b_c"`, `folder_name("", set()) == "catalog"`, `len(folder_name("x" * 50, set())) == 32`.
  - `test_versions_newest_first`: 두 폴더의 `meta.json` `loadedAt` 1, 2 → `[v["name"] for v in versions()] == ["b", "a"]`; `.incoming-x`와 `current`는 목록에 없다.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_catalog_store.py -q` → `ModuleNotFoundError: catalog_store`
- [ ] **Step 3: 구현** — 모든 경로 함수는 부를 때마다 환경 변수와 `current`를 읽는다(모듈 상수로 두지 않음). `folder_name`의 `..`는 폴더 이름 한 칸 안이므로 그대로 둬도 경로를 벗어나지 않는다(`/`가 `_`가 됨).
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `Catalog store: one place says which catalog version folder is in use and where its files are`

### Task 2: 시험 고정본으로 옮기고 모든 경로를 `catalog_store`로

**Files:**
- Move: `catalog/catalog.json`, `catalog/assets/`, `catalog/viewer-data.js` → `tests/fixtures/catalog/` (`git mv`)
- Modify: `.gitignore` (`catalogs/`), `tests/conftest.py`, `pipeline/catalog_model.py:14-15,45`, `pipeline/catalog_rig.py:69`, `pipeline/accessories.py:46`, `pipeline/hair_motion.py:32`, `pipeline/checks.py:224`, `tools/check_all.py:38-40`, `tools/joint_split/server.py:53-54`, `tools/build_catalog_viewer.py`, `tests/test_eye_cover.py:9`
- Test: 기존 시험 전체

**Interfaces:**
- Consumes: Task 1의 `active`, `require`, `catalog_json`, `viewer_data`, `settings_path`, `work_path`, `SEED`, `NoCatalog`
- Produces:
  - `catalog_model.CONFIG_DIR = ROOT/"catalog"`(fixes.json 등 git 설정), `Catalog(path=None)` — None이면 `catalog_store.catalog_json()`(없으면 `NoCatalog`)
  - `catalog_rig.RIGGED = Path(env AVATAR_RIGGED_DIR or catalog_store.work_path("rigged", ROOT/"catalog"/"rigged"))`
  - `accessories.ACCESSORY_PARTS = Path(env or catalog_store.settings_path("accessory_parts.json"))`, `hair_motion.HAIR_MOTION` 같은 방식(`"hair_motion.json"`)
  - `checks.CACHE`, `check_all.RUNS/KEPT/STORE` = env 또는 `work_path("check_cache"|"check_runs"|"check_kept"|"check_store", 지금 경로)`
  - `build_catalog_viewer.build(base: Path, fixes: Path, vendor: Path | None) -> dict` (`{"version", "files", "bytes"}`); `main`은 `--catalog`(기본 `catalog_store.require()`), `--fixes`(기본 `ROOT/"catalog"/"fixes.json"`), `--vendor`(기본 `ROOT/"catalog"/"vendor"`)

- [ ] **Step 1: 기준 기록** — 바꾸기 전 `PYTHONHASHSEED=0 .venv/bin/python -m pytest tests/ -q -x > <workspace>/before.log` → 통과 수를 적어 둔다.
- [ ] **Step 2: 옮기기 · 설정** — `git mv`; `.gitignore`에 `catalogs/`; `tests/conftest.py` 맨 위(파이프라인 모듈을 불러오기 전)에 `os.environ["AVATAR_CATALOG_DIR"] = str(ROOT/"tests"/"fixtures"/"catalog")`, 시험 세션용 빈 임시 폴더로 `os.environ.setdefault("AVATAR_RIGGED_DIR", ...)`(시험이 이 맥의 조각 저장소를 읽거나 쓰지 않게).
- [ ] **Step 3: 경로 바꾸기** — 위 Interfaces대로. `build_catalog_viewer`의 `apply_fixes(catalog, fixes)`와 vendor 복사가 인자를 쓴다. `joint_split/server.py`는 `catalog_store.viewer_data()`(없으면 404). `test_eye_cover.py`는 `catalog_store.catalog_json()`.
- [ ] **Step 4: 전체 시험** — `PYTHONHASHSEED=0 .venv/bin/python -m pytest tests/ -q` → Step 1과 같은 통과 수, 실패 0. 실패하면 그 시험이 읽는 경로를 찾아 `catalog_store`로 바꾼다(시험의 기대값은 바꾸지 않는다).
- [ ] **Step 5: 엔진 기준 파일** — `engine/scripts/fixtures.sh`가 고정본을 쓰게 `AVATAR_CATALOG_DIR`을 넘기고, `engine/scripts/fixtures.sh && (cd engine && cargo test)` → 기준 파일 변화 없음(`git status engine/`), 통과.
- [ ] **Step 6: 커밋** — `Tests: the catalog 0.52.5 moves to a fixture of their own, and every path to the catalog's files goes through catalog_store`

### Task 3: 불러오기 (임시 폴더 → 버전 폴더)

**Files:**
- Modify: `tools/fetch_catalog.py`, `pipeline/catalog_store.py`, `fetch_catalog.sh`
- Test: `tests/test_catalog_store.py`

**Interfaces:**
- Consumes: Task 2의 `build_catalog_viewer.build`
- Produces:
  - `fetch_catalog.download_catalog(master: dict, out: Path, base_url: str | None, progress=None, fetch_fn=fetch) -> dict` — `{"catalog": <주소를 로컬 경로로 바꾼 카탈로그>, "failed": {url: status}}`, `out/catalog.json`을 쓴다. `progress(done, total)`.
  - `catalog_store.check_master(master) -> None` — Global Constraints의 검사, 틀리면 `ValueError`(한국어). 모든 에셋 주소에 `fetch_catalog.local_path`를 미리 불러 경로를 검사하고, 호스트 규칙에 맞지 않는 주소가 있으면 거절.
  - `catalog_store.source_sha(master) -> str` — `json.dumps(master, sort_keys=True, ensure_ascii=False)`의 sha256 앞 16자
  - `catalog_store.find_same(master) -> str | None` — 같은 `sourceSha`의 버전 이름
  - `catalog_store.load_master(master: dict, progress=None, fetch_fn=None) -> str` — 새 버전 폴더 이름. 순서: `check_master` → `CATALOGS/".incoming-<uuid>"` → `master.json` → `download_catalog`(실패가 있으면 `ValueError("에셋 n개를 받지 못했습니다: <앞 5개>")`) → `build(incoming, SEED/"fixes.json", None)` → 설정 두 파일 복사(지금 버전이 있으면 그 `settings_path`, 없으면 `SEED`) → `meta.json` `{"version", "name", "loadedAt", "sourceSha", "from", "items", "slots"}` → `os.rename(incoming, CATALOGS/name)`. 예외면 임시 폴더를 지우고 다시 던진다. `current`는 바꾸지 않는다.
  - `catalog_store.clear_incoming() -> int`
  - `catalog_store.delete_version(name) -> None` — 지금 버전이면 `ValueError("지금 쓰는 카탈로그는 지울 수 없습니다")`, 목록에 없으면 `ValueError`
  - CLI: `python pipeline/catalog_store.py load <master.json> [--use]`, `list`, `use <name>`

- [ ] **Step 1: 시험 작성** — 시험용 마스터는 고정본 `catalog.json`의 로컬 경로(`assets/<folder>/<file>`)를 `https://test.s3.amazonaws.com/<folder>/<file>`로 바꿔 만든다(helper `master_of_fixture()`); 가짜 `fetch_fn(url, dest, base_url)`은 고정본 `assets/<folder>/<file>`을 복사하고 `(url, "ok")`.
  - `test_a_master_loads_into_a_new_folder`: `load_master(m, fetch_fn=fake) == "0.52.5"`; 폴더에 `catalog.json`, `viewer-data.js`, `master.json`, `meta.json`, `accessory_parts.json`, `hair_motion.json`; `meta["sourceSha"] == source_sha(m)`; `current` 없음(바뀌지 않음); `.incoming-*` 없음.
  - `test_the_same_master_is_found`: 한 번 불러온 뒤 `find_same(m) == "0.52.5"`; 한 글자 바꾼 마스터는 None이고 불러오면 `"0.52.5-2"`, 처음 폴더의 파일 해시는 그대로.
  - `test_settings_come_from_the_version_in_use`: 버전 a를 불러와 `set_current("0.52.5")`, 그 `hair_motion.json`에 `{"hair017": ...}` 쓰기 → 다음 불러오기의 폴더에 같은 내용; `current`가 없을 때는 `SEED`의 내용.
  - `test_a_failed_download_leaves_nothing`: 가짜가 한 주소에 `(url, "failed: 404")` → `ValueError`에 `"받지 못했습니다"`, `versions() == []`, `.incoming-*` 없음.
  - `test_a_master_with_a_bad_asset_url_is_refused`: `http://` 주소, `https://evil.example/x/y.svg`, `https://test.s3.amazonaws.com/../y.svg` 각각 → `ValueError`, `fetch_fn`이 불리지 않음, 폴더 없음.
  - `test_wrong_masters_are_refused`: `[]`, `{"slots": {}}`, `{"version": "1", "slots": [], "tabs": []}`, 10MB 초과 → `ValueError`.
  - `test_leftover_incoming_is_cleared`: `.incoming-x/` 만들고 `clear_incoming() == 1`.
  - `test_the_version_in_use_cannot_be_deleted`: 두 버전, 하나를 current → 그것은 `ValueError`, 다른 것은 지워짐.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_catalog_store.py -q` → 새 시험들이 `AttributeError`로 FAIL
- [ ] **Step 3: 구현** — `download_catalog`은 지금 `main`의 내려받기 · `rewrite` · `catalog.json` 쓰기를 그대로 옮기고 `main`은 그것을 부른다. `fetch_catalog.sh`는 `pipeline/catalog_store.py load "$MASTER" --use`를 부른다(사용법 글도 고침).
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS
- [ ] **Step 5: 커밋** — `Catalog store: a master catalog loads into a folder of its own (made aside, put in at once, nothing left when it fails)`

### Task 4: 서버 — 목록 · 불러오기 작업 · 전환(재시작) · 지우기 · 카탈로그 없음 · 옮기기

**Files:**
- Modify: `tools/studio_server.py`, `pipeline/catalog_store.py`
- Test: `tests/test_catalog_server.py` (새, `test_motion_create_server`의 `server` 픽스처를 쓴다)

**Interfaces:**
- Consumes: Task 3의 `check_master`, `find_same`, `load_master`, `delete_version`, `versions`, `set_current`, `clear_incoming`, Task 1의 `active_name`, `NoCatalog`
- Produces:
  - `GET /api/catalogs` → `{"current": active_name(), "versions": versions()}`
  - `POST /api/catalogs/load {"master": {...}}` → 같은 것이 있으면 `{"same": name}`; 아니면 `check_master` 후 작업 `action: "catalog"`(일반 큐, `inputs`에 마스터) → `{"job"}`. 작업의 `result`는 `{"name"}`.
  - `POST /api/catalogs/switch {"name"}` → 일반 큐나 만들기 큐에 queued/running 작업이 있으면 409 「작업이 끝나면 바꿀 수 있습니다」; 목록에 없는 이름 400; 아니면 `set_current(name)`, 응답 `{"restarting": true}`를 보낸 뒤 `restart()`.
  - `POST /api/catalogs/delete {"name"}` → 같은 작업 검사 409, `delete_version` (`ValueError` → 400) → `{"versions": versions()}`
  - `restart()` — 별도 스레드에서 0.3초 뒤 `server.shutdown()`; `server_close()`; `os.execv(sys.executable, [sys.executable, *sys.argv])`. 시험에서는 `studio_server.restart`를 바꿔 끼워 호출만 기록.
  - 요청 처리에서 `catalog_store.NoCatalog`는 409 `{"error": "카탈로그를 먼저 불러오세요", "noCatalog": true}`
  - 정적 파일: `/viewer-data.js` → `catalog_store.viewer_data()`; 카탈로그가 없으면 본문 `window.AVATAR_CATALOG = null; window.AVATAR_FILES = {}; window.AVATAR_THUMBS = {};`. `/assets/...` → `catalog_store.assets()` 아래(`..` 거절).
  - `catalog_store.migrate_legacy() -> str | None` — env `AVATAR_CATALOG_DIR`이 없고, `CATALOGS`에 버전이 없고, `ROOT/"catalog"/"rigged"`가 있으면: `tests/fixtures/catalog`를 `CATALOGS/"0.52.5"`로 복사(`meta.json` 작성, `from: null`), `catalog/rigged` · `build/check_runs` · `build/check_cache` · `build/check_store` · `check_kept`를 그 안으로 옮기고(`shutil.move`, 없으면 건너뜀), `SEED`의 설정 두 파일 복사, `set_current`. 옮긴 이름 또는 None. 서버 `main()`이 `bind` 전에 `clear_incoming()`과 함께 부르고, 옮겼으면 그 줄을 출력한다. **주의:** 모듈 경로 상수는 import 때 정해지므로, 옮긴 뒤에는 `restart()`처럼 자기 자신을 다시 실행한다.
  - `MOTION_POSTS`에 `/api/catalogs/load`, `/api/catalogs/switch`, `/api/catalogs/delete`.

- [ ] **Step 1: 시험 작성** — `tests/test_catalog_server.py` (서버는 `AVATAR_CATALOGS_DIR=tmp`, 가짜 내려받기는 `monkeypatch.setattr(catalog_store, "default_fetch", fake)` — Task 3에서 `load_master`의 `fetch_fn=None`이 `default_fetch`를 쓰게 한다)
  - `test_catalogs_are_listed_and_loaded`: `GET` → 버전 없음; `POST load {"master": m}` → 작업, 끝나면 `result == {"name": "0.52.5"}`; `GET`의 `versions`에 있음; 다시 `POST load` → `{"same": "0.52.5"}`.
  - `test_a_switch_writes_current_and_restarts`: 기록용 `restart` → `POST switch {"name": "0.52.5"}` == `{"restarting": true}`, `current` 내용 `"0.52.5"`, `restart` 한 번.
  - `test_switch_and_delete_wait_for_jobs`: queued 작업 하나를 `jobs`에 넣고 → 둘 다 409, `current` 그대로, 폴더 그대로.
  - `test_names_outside_the_list_are_refused`: `switch {"name": "../x"}`, `delete {"name": "nope"}` → 400; 지금 버전 delete → 400.
  - `test_no_catalog_answers_409_and_an_empty_viewer_data`: 시험 고정본 env를 지운 서버(`AVATAR_CATALOG_DIR` 없음, 빈 `CATALOGS`) → `POST /api/item-motion/item` 409 `noCatalog`, `GET /viewer-data.js` 본문에 `window.AVATAR_CATALOG = null`.
  - `test_the_catalog_endpoints_refuse_other_sites`: 세 POST에 `Origin: http://evil.example` → 403.
  - `test_legacy_work_moves_once(tmp_path, monkeypatch)`: `ROOT`를 가리키는 값들을 tmp로 바꿔(`catalog_store.ROOT`, `SEED`, 고정본 경로 상수 `FIXTURE`) `catalog/rigged/x`, `build/check_runs/r` 만들기 → `migrate_legacy() == "0.52.5"`, `catalogs/0.52.5/rigged/x`, `catalogs/0.52.5/check_runs/r`, 원래 자리 없음, `current == "0.52.5"`; 두 번째 호출 None.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_catalog_server.py -q` → 404/AttributeError로 FAIL
- [ ] **Step 3: 구현** — 위 Interfaces. 작업 `catalog`의 진행은 `progress(done, total, f"에셋 {done}/{total}")`, 끝은 `"카탈로그 불러오기 완료"`. 작업 이름표 `f"카탈로그 불러오기: {master['version']}"`. `worker`의 이름 표에 `"catalog": "카탈로그 불러오기"`.
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS, 이어서 `tests/test_motion_create_server.py tests/test_item_motion_server.py -q` → PASS
- [ ] **Step 5: 커밋** — `Studio server: catalogs listed, loaded as a job, switched to by a restart, and deleted; with none, a 409 and an empty viewer data`

### Task 5: 페이지 — 싣기 · 카탈로그 없음 화면 · 카탈로그 메뉴

**Files:**
- Create: `catalog/studio/boot.js`, `catalog/studio/catalogs.js`
- Modify: `catalog/viewer.html` (스크립트 태그, `#meta` 옆 `#catalog-menu`, 카탈로그 없음 화면 CSS), `catalog/studio/avatar.js:6-10`
- Test: `tests/viewer_catalogs.js` (새, puppeteer), `tests/test_viewer.py`

**Interfaces:**
- Consumes: Task 4의 엔드포인트
- Produces:
  - `boot.js`: `STUDIO_SCRIPTS = ["rig_engine.js", "studio/avatar.js", "studio/motion.js", …지금 viewer.html의 순서 그대로…, "studio/itemedit.js", "studio/main.js"]`. `window.AVATAR_CATALOG`가 있으면 `studio/catalogs.js`와 이 목록을 `async = false`인 `<script>`로 순서대로 더한다. 없으면 `studio/catalogs.js`만 싣고 `showNoCatalog()`.
  - `catalogs.js`(다른 스튜디오 스크립트에 기대지 않음: 자기 `fetch` 도우미):
    - `showNoCatalog()` — `document.body`를 「카탈로그 없음」 제목, 설명(「맥에 있는 마스터 카탈로그 json을 불러오세요. 에셋을 내려받아 이 맥에만 둡니다」), 「카탈로그 불러오기」 단추로 바꾼다. 서버 없이(`file://`) 열었으면 「스튜디오 서버로 열어야 합니다(./studio.sh --open)」.
    - `loadCatalogFile(file)` — 10MB 넘으면 거절 문구; `JSON.parse` 실패 문구; 확인 `confirm("<version>을 불러옵니다 · 슬롯 n개 · 아이템 m개\n에셋을 내려받고, 지금 버전의 아이템 모션 설정을 복사해 시작합니다")`(n, m은 json의 slots에서 셈, 취소면 아무것도 보내지 않음); `POST /api/catalogs/load`; `same`이면 `confirm("<name>은 이미 불러온 버전입니다. 그 버전으로 바꿀까요?")` 후 `switchCatalog`; 작업이면 진행을 보이며 기다렸다가(실패면 이유) `switchCatalog(result.name)`.
    - `switchCatalog(name)` — `POST /api/catalogs/switch`, 409면 문구; 그 뒤 `/api/catalogs`를 0.5초마다(최대 60초) 물어 `current === name`이면 `location.reload()`, 넘으면 「서버가 돌아오지 않습니다」.
    - `renderCatalogMenu()` — `#catalog-menu`(카탈로그가 있을 때): 「카탈로그 ▾」 단추, 펼치면 버전마다 `이름 · 불러온 날짜`(지금 것 표시, 누르면 확인 후 전환), 지금 것이 아닌 버전의 「지우기」(`confirm("<name>과 그 버전에서 한 모션 작업이 지워집니다. 지울까요?")`), 「다른 카탈로그 불러오기」(파일 선택).
    - 문구는 `textContent`로만 넣는다(버전 이름은 사용자 파일에서 왔다).
  - 설계 3절은 「카탈로그가 없을 때 탭마다 안내」였으나, 스튜디오 스크립트 전체가 카탈로그를 전제로 해서 페이지 전체를 카탈로그 없음 화면 하나로 바꾼다(Ruling: 결과는 같고 — 카탈로그 없이 쓸 수 있는 탭이 사실상 없음 — 스크립트마다 빈 상태를 넣지 않는다).
  - `avatar.js`의 `if (!RAW)` 줄은 남겨 두되 boot.js가 그 경우 싣지 않으므로 닿지 않는다(주석으로 적음).
- [ ] **Step 1: 시험 작성**
  - `tests/viewer_catalogs.js <url> <master.json path>`: 빈 `CATALOGS`의 서버(시험 쪽이 가짜 내려받기를 쓰도록 환경 변수 `AVATAR_CATALOG_FETCH_FROM=<고정본 폴더>` — Task 4의 서버가 이 값이 있으면 `default_fetch` 대신 그 폴더에서 복사)에서 페이지를 열어 `{noCatalog: 제목 글, button: 단추 글, errors: []}` 기록; 파일 선택에 마스터를 넣어 불러오기 → 서버가 다시 켜지고 페이지가 새로 읽힌 뒤 `#meta` 글이 `카탈로그 0.52.5 · 슬롯 …`로 시작, `#catalog-menu` 펼쳐 버전 목록 `["0.52.5"]` 기록.
  - `tests/test_viewer.py::test_a_studio_without_a_catalog_loads_one_from_a_file`: 위 스크립트를 돌려 `noCatalog == "카탈로그 없음"`, `button == "카탈로그 불러오기"`, 불러온 뒤 meta가 `"카탈로그 0.52.5"`로 시작, `errors == []`. (서버를 다시 실행하므로 `run_server`가 아니라 서버 프로세스를 직접 띄우고 시험 끝에 종료.)
  - `test_every_tab_opens_without_a_script_error`(기존)가 boot.js로도 통과.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_viewer.py -q -k "without_a_catalog"` → FAIL
- [ ] **Step 3: 구현** — 위 Interfaces. `AVATAR_CATALOG_FETCH_FROM`은 `catalog_store.default_fetch`가 읽는다: 값이 있으면 네트워크 대신 그 폴더의 `assets/<folder>/<file>`을 복사(문서에 「시험 전용」으로 적음).
- [ ] **Step 4: 통과 확인** — `.venv/bin/python -m pytest tests/test_viewer.py -q` → PASS
- [ ] **Step 5: 커밋** — `Studio page: with no catalog it asks for a master catalog file, and the catalog menu lists, switches, loads and deletes versions`

### Task 6: 문서 · 전체 확인

**Files:**
- Create: `docs/catalog-versions.md`
- Modify: `CLAUDE.md`(확인 방법 줄: 카탈로그는 `catalogs/`, 처음엔 스튜디오에서 불러온다, 시험은 고정본), `fetch_catalog.sh` 머리 글, `docs/engine-app-guide.md`는 바뀐 것 없으면 그대로

- [ ] **Step 1: 문서** — `docs/catalog-versions.md`: 폴더 구조, 불러오기 · 전환 · 지우기, 버전마다 따로인 것과 하나인 것(설계 4절 표), 예전 구조 옮기기, 시험 고정본과 `AVATAR_CATALOG_DIR` · `AVATAR_CATALOG_FETCH_FROM`, 2단계에 남긴 것.
- [ ] **Step 2: 전체 시험** — `PYTHONHASHSEED=0 .venv/bin/python -m pytest tests/ -q` → 실패 0; `engine/scripts/fixtures.sh && (cd engine && cargo test)` → 통과
- [ ] **Step 3: 커밋** — `Docs: catalogs are loaded per Mac into a folder each version, switched between in the studio`
