# 스튜디오 맥 앱 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지금 스튜디오를 연기 · 출시 그룹과 모아보기 · 모션 점검 없이, Python과 화면 엔진까지 담은 맥 앱(`.dmg`) 하나로 만든다.

**Architecture:** Electron 앱(`app/`)이 앱 안의 Python 3.12 배포본으로 지금 서버(`tools/studio_server.py`)를 띄우고 자기 창에 화면을 보인다. 서버는
`AVATAR_DATA_DIR`가 주어지면 저장소 뿌리 대신 그 폴더에 쓰고(`pipeline/app_paths.py`), `AVATAR_APP=1`이면 빼는 기능을 숨기고 그 엔드포인트를 404로
답한다. 빌드 스크립트가 Python 배포본 · 패키지 · git이 추적하는 소스를 앱에 넣고 ad-hoc 서명한 `.dmg`를 만든다.

**Tech Stack:** Python 3.12(python-build-standalone, aarch64-apple-darwin install_only), 지금 `requirements.txt`, Electron + electron-builder(Node는 빌드 맥에만),
pytest, node:test(앱 셸의 순수 함수), puppeteer-core 화면 시험(지금 방식, 개발 맥에서만).

**Spec:** `docs/superpowers/specs/2026-11-24-studio-mac-app-design.md`

## Global Constraints

- 저장소의 `./studio.sh`는 바뀌지 않는다: 모든 탭, 같은 저장 경로, 지금 시험 결과(`AVATAR_DATA_DIR` · `AVATAR_APP`이 없으면 지금과 똑같다).
- 앱은 자기 묶음 안에 아무것도 쓰지 않는다. 쓰는 곳: 데이터 `~/Library/Application Support/Avatar Studio/`, 내보내기 `~/Documents/Avatar Studio/Exports/`,
  로그 `~/Library/Logs/Avatar Studio/server.log`.
- 앱의 환경: `AVATAR_APP=1`, `AVATAR_DATA_DIR=~/Library/Application Support/Avatar Studio`, `AVATAR_OUTPUT_DIR=~/Documents/Avatar Studio/Exports`,
  `PYTHONDONTWRITEBYTECODE=1`.
- 이미 있는 `AVATAR_*` 환경 변수(`AVATAR_CATALOGS_DIR`, `AVATAR_SETS_DIR`, `AVATAR_USER_MOTIONS_DIR`, `AVATAR_OUTPUT_DIR`, `AVATAR_MOTION_DRAFTS_DIR`,
  `AVATAR_ITEM_DRAFTS_DIR`, `AVATAR_MOTION_IMPORTS_DIR`, `AVATAR_TIMING_LOG`, `AVATAR_MOTION_TYPES`, ...)는 `AVATAR_DATA_DIR`보다 먼저 쓴다.
- 앱에서 빼는 것: 연기 그룹(액팅 · 채팅), 출시 그룹(점검 · 패키지), 움직임 그룹의 모아보기, 움직임 > 아바타 탭의 「점검」 단추(`btn-check-motions`)와 점검 배지.
- 앱에서 남는 흐름은 `node` · Chrome · `llama-server` · Rust를 부르지 않는다. 받는 맥에 설치를 요구하지 않는다(「이 맥의 Claude Code」 방식만 예외).
- 지원: Apple Silicon, macOS 14 이상(`LSMinimumSystemVersion` 14.0). 서명 · 공증 없음, 모든 실행 파일 ad-hoc 서명.
- 앱 버전 = `<YYYYMMDD>-<git 짧은 해시>`, 커밋하지 않은 변경이 있으면 빌드가 멈춘다(`--dirty`면 `-dirty`를 붙여 허용).
- 작업 내보내기: 상단 「설정」 옆 「작업 내보내기」, `AVATAR_OUTPUT_DIR` 아래 `work-<YYYY-MM-DD_NN>.zip`. API 키 · `.env.local`은 담지 않는다.
- API 키는 로그 · 오류 문구 · zip · 앱 묶음에 넣지 않는다(지금 규칙).
- 화면 글은 `esc` / `textContent`로만. 커밋 제목은 바뀐 동작을 영어 문장으로, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 끝날 때 `.venv/bin/python -m pytest tests/` 전체가 통과한다.

## Review Focus

1. 데이터 폴더 경로에 공백과 한글이 있다(`Application Support`, 한글 사용자 이름) → 서버 · 작업 · 내보내기가 그대로 동작해야 한다. (Task 3 시험의 데이터 폴더 이름에 공백과 한글을 넣는다)
2. 앱을 `.dmg`에서 바로 열거나 Gatekeeper가 옮겨 실행(읽기 전용 위치)해도 동작해야 한다. (Task 3: 소스 폴더를 읽기 전용으로 만들어 돌린다)
3. 카탈로그 전환으로 서버가 `os.execv`로 다시 켜질 때 앱이 「멈췄습니다」를 띄우지 않고, 다시 켜진 서버도 데이터 폴더에 쓴다. (Task 3: 전환 뒤의 쓰기도 확인, Task 6: 같은 pid면 멈춤으로 보지 않음)
4. 생성 작업이 도는 중에 창을 닫으면 작업 프로세스까지 모두 끝나야 한다(남은 Python이 CPU를 쓰지 않게). (Task 6 `killTree` 시험)
5. 앱을 두 번 열거나 포트 8765를 다른 프로그램이 쓰고 있어도 열려야 한다. (Task 6 `freePort` 시험, 단일 인스턴스)

---

### Task 1: 쓰는 곳을 한 곳에서 정하기 (`pipeline/app_paths.py`)

**Files:**
- Create: `pipeline/app_paths.py`, `tests/test_app_paths.py`
- Modify (각 경로를 `app_paths`로): `pipeline/catalog_store.py`(`catalogs_dir`, `migrate_legacy`는 `AVATAR_DATA_DIR`가 있으면 건너뜀), `pipeline/local_settings.py`(`ENV_FILE`),
  `tools/fetch_catalog.py`(`ENV_FILE`), `pipeline/user_motions.py`(`USER_MOTIONS_DIR`), `pipeline/motion_ai.py`(`USAGE_LOG`), `pipeline/motion_graphics.py`(`GRAPHICS_DIR`),
  `pipeline/generated.py`(`GEN_DIR`), `pipeline/catalog_rig.py`(`WORK`), `pipeline/catalog_scene.py`(`build_scene`의 기본 `out_dir`, `--out` 기본값),
  `pipeline/motion_types.py`(`MOTION_TYPES`의 읽기 · 쓰기), `tools/studio_server.py`(`SETS_DIR`, `OUTPUT_DIR`, `DRAFTS_DIR`, `ITEM_DRAFTS_DIR`, `IMPORTS_DIR`,
  `TIMING_LOG`, `ITEM_PREVIEW_WORK`)
- 바꾸지 않음: 앱에서 쓰지 않는 개발 도구(`pipeline/build.py`, `compose_svg.py`, `register.py`, `engine_bundle.py`, `checks.py`의 캐시)

**Interfaces:**
- Produces:
  - `app_paths.data_root() -> Path`: `AVATAR_DATA_DIR`(있으면, `~` 펼침) 아니면 저장소 뿌리. 호출할 때마다 환경을 읽는다.
  - `app_paths.data_path(*parts: str) -> Path`: `data_root().joinpath(*parts)`.
  - `app_paths.in_app_data() -> bool`: `AVATAR_DATA_DIR`가 있는가.
  - `app_paths.writable_setting(rel: str) -> tuple[Path, Path]`: `(읽을 파일, 쓸 파일)`. 쓸 파일 = `data_path(rel)`. 읽을 파일 = 쓸 파일이 있으면 그것, 없으면 `ROOT / rel`.
    (`rel` 예: `"catalog/motion_types.json"`. 데이터 뿌리가 저장소면 둘 다 git 파일이다.)

- [ ] **Step 1: 실패하는 시험** — `tests/test_app_paths.py`:

```python
def test_without_the_variable_the_root_is_the_repository(monkeypatch): ...  # data_root() == ROOT, in_app_data() is False
def test_the_variable_moves_the_root_and_expands_home(monkeypatch, tmp_path): ...  # "~/x" → Path.home()/"x"
def test_every_writer_follows_the_data_root(monkeypatch, tmp_path):
    # AVATAR_DATA_DIR=tmp_path, 관련 모듈을 importlib.reload 한 뒤:
    assert catalog_store.catalogs_dir() == tmp_path / "catalogs"
    assert local_settings.ENV_FILE == tmp_path / ".env.local"
    assert user_motions.USER_MOTIONS_DIR == tmp_path / "user_motions"
    assert motion_ai.USAGE_LOG == tmp_path / "build" / "motion_ai_usage.jsonl"
    # ... GRAPHICS_DIR, GEN_DIR, catalog_rig.WORK, studio_server 의 7개 상수도 같은 식(아래 Step 3 목록)
def test_an_existing_variable_wins_over_the_data_root(monkeypatch, tmp_path): ...  # AVATAR_SETS_DIR 등
def test_a_studio_written_setting_is_read_from_git_till_saved(tmp_path, monkeypatch):
    # motion_types: 저장 전 읽기는 catalog/motion_types.json, 저장하면 tmp_path/catalog/motion_types.json 에 생기고 그 뒤 그것을 읽음, git 파일 그대로
def test_no_legacy_move_with_a_data_root(monkeypatch, tmp_path): ...  # migrate_legacy() is None
```

- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_app_paths.py -q` → `ModuleNotFoundError: app_paths`
- [ ] **Step 3: 구현** — `app_paths.py`(import는 `os`, `pathlib`뿐. 모든 pipeline 모듈이 import할 수 있게). 위 Files의 상수를 `Path(os.environ.get("<기존 변수>") or app_paths.data_path(...))`
  모양으로 바꾼다(기존 변수가 없던 것은 `app_paths.data_path(...)`만). `motion_types`는 읽기에 `writable_setting(...)[0]`, 쓰기에 `[1]`(부모 폴더 만들기).
  저장소에서 그 밖에 저장소 뿌리에 쓰는 곳을 `grep -rn 'ROOT / "' pipeline tools/studio_server.py tools/fetch_catalog.py tools/build_catalog_viewer.py`로 한 번 더 찾고,
  앱에 남는 흐름이 쓰는 것이면 같은 방식으로 옮긴다. 찾은 것과 옮기지 않은 것(이유)을 보고서에 적는다.
- [ ] **Step 4: 통과 확인** — `.venv/bin/python -m pytest tests/test_app_paths.py -q`, 이어서 전체 `.venv/bin/python -m pytest tests/ -q`(저장소 동작이 그대로인지)
- [ ] **Step 5: 커밋** — 제목 예: `Studio: what it writes goes under AVATAR_DATA_DIR when it is given, the repository as before when not` (설계 문서와 이 계획 파일도 함께 커밋)

### Task 2: 앱 모드 — 빼는 기능을 숨기고 막기

**Files:**
- Modify: `tools/studio_server.py`(`GET /app-mode.js`, 앱 모드의 404, 작업 종류 거절, 머리 docstring), `catalog/viewer.html`(`<script src="app-mode.js">`를 스튜디오 스크립트보다 먼저),
  `catalog/studio/main.js`(앱 모드에서 탭 단추 숨김), `catalog/studio/motion.js`·`checks.js`(점검 단추 · 배지)
- Test: `tests/test_app_mode.py`, `tests/viewer_app_mode.js` + `tests/test_viewer.py`에 그것을 돌리는 시험 하나

**Interfaces:**
- Produces:
  - `studio_server.APP_MODE: bool` (`os.environ.get("AVATAR_APP") == "1"`, import 때 정함)
  - `studio_server.app_blocked(method: str, path: str) -> bool`: 앱 모드에서 막는 요청인가(앱 모드가 아니면 늘 False).
  - `GET /app-mode.js` → `window.AVATAR_APP = {"version": <APP_VERSION 환경 변수 또는 "">};` 또는 앱 모드가 아니면 `window.AVATAR_APP = null;`
  - 페이지: `window.AVATAR_APP`가 참이면 `data-mode`가 `acting` · `chat` · `check` · `package` · `lab`인 단추와 그룹 제목(「연기」, 「출시」), `#btn-check-motions`,
    모션 카드의 점검 배지를 그리지 않는다. `setMode`가 그 모드로 가려 하면 `edit`으로 간다.

- [ ] **Step 1: 실패하는 시험** — `tests/test_app_mode.py`(서버를 `AVATAR_APP=1`로 띄우는 기존 서버 fixture 방식):

```python
BLOCKED = [("POST", "/api/acting"), ("POST", "/api/acting/write"), ("POST", "/api/chat"), ("POST", "/api/chat/prepare"),
           ("GET", "/api/chat/options"), ("POST", "/api/checks"), ("POST", "/api/check-runs"), ("GET", "/api/check-runs"),
           ("POST", "/api/check-ignores"), ("PUT", "/api/check-ignores"), ("GET", "/api/engine-package"), ("POST", "/api/engine-package"),
           ("POST", "/api/lab/joints/package"), ("GET", "/lab/joints/")]
def test_the_left_out_features_answer_404_in_the_app(app_server): ...  # 각각 404
def test_jobs_of_left_out_features_are_refused_in_the_app(app_server): ...  # POST /api/jobs action이 점검·패키지 종류면 404(기존 작업 종류 이름을 코드에서 확인)
def test_the_kept_features_answer_in_the_app(app_server): ...  # /viewer.html, /api/catalogs, /api/manifest(카탈로그 있을 때), /api/sets, /api/motion-types, /api/rig/options 200
def test_app_mode_js(app_server, server): ...  # 앱: window.AVATAR_APP = {...}, 저장소: window.AVATAR_APP = null
def test_without_app_mode_nothing_is_blocked(server): ...  # BLOCKED 가 404가 아님(지금 응답 그대로)
```
  목록은 화면 코드(`catalog/studio/*.js`의 `fetch`/`fetchJson`)를 보고 확정한다: 남는 탭(편집 · 세트 · 아바타 · 헤어 · 악세사리 · 바디템 · 리깅 · 히스토리, 모션 만들기,
  아이템 편집)이 쓰는 경로는 막지 않는다(예: 리깅 탭이 `/api/models`를 쓰면 남긴다). 확정한 목록을 서버 docstring에 적는다.
  `tests/viewer_app_mode.js`: 앱 모드 서버의 페이지에서 `#modes button[data-mode]` 목록이 `["edit","saved","motion","hairitems","accitems","bodyitems","rig","history"]`이고,
  「연기」 · 「출시」 그룹 제목이 없고, `#btn-check-motions`가 보이지 않음을 출력 → `test_viewer.py`가 확인.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_app_mode.py tests/test_viewer.py -q -k app`
- [ ] **Step 3: 구현** — `app_blocked`를 `do_GET`/`do_POST`/`do_PUT`/`do_DELETE` 맨 앞에서 부른다(404, `{"error": "앱에 없는 기능입니다"}`).
- [ ] **Step 4: 통과 확인** — 같은 명령, 이어서 전체 시험
- [ ] **Step 5: 커밋** — `Studio: in the app the acting, release, 모아보기 and motion check features are hidden and their endpoints answer 404`

### Task 3: 앱처럼 돌리는 통합 시험 (읽기 전용 소스 + 데이터 폴더)

**Files:**
- Create: `tests/test_app_like_run.py` (느린 시험이면 기존 느린 시험의 표시 방식을 따른다)
- Modify: Task 1 · 2에서 빠진 쓰기 경로가 나오면 그 모듈

**Interfaces:**
- Consumes: Task 1 `app_paths`, Task 2 앱 모드.

- [ ] **Step 1: 시험 작성** — `test_the_app_runs_from_a_read_only_copy_and_writes_only_to_its_folders(tmp_path)`:
  1. `git ls-files`의 소스를 `tmp_path/"src"`로 복사하고 `chmod -R a-w`(시험 끝에 되돌림).
  2. 데이터 `tmp_path/"Application Support"/"아바타 스튜디오"`, 내보내기 `tmp_path/"Exports 폴더"`(공백 · 한글).
  3. 데이터 폴더에 시험 고정본 마스터를 `AVATAR_CATALOG_FETCH_FROM=tests/fixtures/catalog`로 불러와 지금 버전으로 둔다(복사본의 `pipeline/catalog_store.py load ... --use`를 그 Python으로).
  4. `PATH`에서 `node`가 있는 폴더를 뺀 환경으로 복사본의 `tools/studio_server.py`를 `.venv/bin/python`으로 띄운다(`AVATAR_APP=1`, `AVATAR_DATA_DIR`, `AVATAR_OUTPUT_DIR`,
     `PYTHONDONTWRITEBYTECODE=1`, `MOTION_AI=fake`, 이 맥의 사용자 모션 · 시안 폴더를 보지 않게).
  5. 흐름: `/api/manifest`, 아이템 두 개 · 모션 하나 생성 작업을 끝까지, 아이템 모션 저장(`/api/item-motion/save`), 세트 저장(`PUT /api/sets/<id>`), Lottie 내보내기,
     설정 저장(`/api/motion-ai/settings`, 가짜 키), 모션 만들기 한 번(가짜 연결), 카탈로그 전환(같은 버전을 하나 더 불러와 전환 → 서버 재시작을 기다림) 뒤 세트 하나 더 저장.
  6. 확인: 모든 요청이 성공, 서버 로그에 `PermissionError` · `Read-only`가 없음, `src` 아래 파일 목록과 내용이 시작 때와 같음, 데이터 폴더에 `catalogs/` · `build/` · `sets/` · `.env.local`이 있고,
     내보내기 폴더에 `<YYYY-MM-DD_NN>/`가 있음, 로그와 응답 어디에도 가짜 키 값이 없음.
- [ ] **Step 2: 돌려 실패를 본다** — `.venv/bin/python -m pytest tests/test_app_like_run.py -q`. 실패하면 그 쓰기를 Task 1 방식으로 옮긴다(시험을 느슨하게 하지 않는다).
- [ ] **Step 3: 통과 확인** — 같은 명령, 이어서 전체 시험
- [ ] **Step 4: 커밋** — `Tests: the studio runs as the app does, from a read-only copy, writing only to its data and export folders`

### Task 4: 「이 맥의 Claude Code」를 Finder에서 연 앱에서도 찾기

**Files:**
- Modify: `pipeline/local_settings.py`(`claude_path`)
- Test: `tests/test_local_settings.py`

**Interfaces:**
- Produces: `local_settings.claude_path() -> str | None` (같은 이름 · 반환). 찾는 순서: `shutil.which("claude")` → `CLAUDE_PLACES`(순서대로 `~/.local/bin/claude`,
  `~/.claude/local/claude`, `/opt/homebrew/bin/claude`, `/usr/local/bin/claude`, `~/.nvm/versions/node/*/bin/claude` 가운데 가장 새 버전) → 로그인 셸
  `["/bin/zsh", "-lc", "command -v claude"]`(시간 제한 3초, 결과는 실행 가능한 파일일 때만). 처음 찾은 값을 프로세스 안에서 기억한다.

- [ ] **Step 1: 실패하는 시험** — `test_claude_is_found_in_a_usual_place_when_the_path_lacks_it`(PATH 비움, HOME을 tmp로, `~/.claude/local/claude` 실행 파일 → 그 경로),
  `test_claude_is_found_through_the_login_shell`(셸 호출을 monkeypatch), `test_no_claude_is_none`(모두 없음 → None, 셸 시간 초과도 None).
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_local_settings.py -q -k claude`
- [ ] **Step 3: 구현** — 설정 화면 문구는 지금 것(「이 맥에서 claude(Claude Code)를 찾지 못했습니다. …」)을 그대로 쓴다.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `Motion AI settings: Claude Code is found in its usual places and through the login shell, as an app opened from Finder has no terminal PATH`

### Task 5: 작업 내보내기

**Files:**
- Modify: `tools/studio_server.py`(`POST /api/export/work`, `reveal_export`가 zip도 받게, 머리 docstring), `catalog/viewer.html`(「설정」 옆 `#btn-export-work`),
  `catalog/studio/main.js`(단추 동작)
- Test: `tests/test_work_export.py`

**Interfaces:**
- Produces:
  - `studio_server.export_work(today=None) -> dict`: `{"path": "<OUTPUT_DIR 이름>/work-<YYYY-MM-DD_NN>.zip", "files": [zip 안의 이름...]}`. 번호는 같은 날의 다음 번호
    (`export_folder`와 같은 규칙, 이름만 `work-` + `.zip`).
  - zip 안: `manifest.json` `{"app": APP_VERSION 또는 git 짧은 해시, "made": ISO 시각, "catalog": {"name", "version"} | null, "files": [...]}`;
    `catalog/accessory_parts.json`, `catalog/hair_motion.json`, `catalog/reviewed.json`(있으면: 지금 버전 폴더의 파일); `settings/motion_types.json`(데이터 폴더 복사본이 있을 때만);
    `user_motions/<name>.json`(`.trash/` 제외); `sets/<id>.json`.
  - 「작업 내보내기」를 누르면 `POST /api/export/work` 뒤 `POST /api/export/reveal {"path"}`로 Finder에서 보인다. 실패하면 토스트로 서버의 글.
  - `POST /api/export/work`는 모션 만들기 엔드포인트처럼 다른 사이트 요청을 거절한다(`MOTION_POSTS`에 더함).

- [ ] **Step 1: 실패하는 시험** — `test_the_work_export_holds_the_settings_motions_and_sets`(파일 목록과 manifest), `test_the_work_export_never_holds_the_key`(`.env.local`에 가짜 키 → zip 어디에도 그 값이 없음),
  `test_trashed_motions_stay_out`, `test_two_exports_a_day_take_two_numbers`(`work-<날짜>_01.zip`, `_02`), `test_without_a_catalog_the_export_still_holds_motions_and_sets`(`catalog: null`),
  `test_reveal_takes_a_work_zip`, `test_other_sites_cannot_export_work`.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_work_export.py -q`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — 같은 명령, 전체 시험
- [ ] **Step 5: 커밋** — `Studio: 작업 내보내기 puts the item settings, the designer's motions and the sets in one work zip for the developers`

### Task 6: Electron 셸 (`app/`)

**Files:**
- Create: `app/package.json`, `app/package-lock.json`, `app/main.js`, `app/lib.js`, `app/pages/starting.html`, `app/pages/stopped.html`, `app/test/lib.test.js`, `app/README.md`(개발 실행)
- Modify: `.gitignore`(`app/node_modules/`, `dist/`, `app/build/`)

**Interfaces:**
- Consumes: Task 2 `GET /app-mode.js`의 버전 표시, 서버 인자 `--port`.
- Produces (`app/lib.js`, 순수 함수 · node:test로 시험):
  - `freePort(): Promise<number>` — 127.0.0.1의 빈 포트.
  - `serverEnv(home: string, base: object, version: string): object` — Global Constraints의 네 변수 + `APP_VERSION`을 더한 환경(경로는 `home` 기준).
  - `pythonCommand(resources: string, dev: boolean, repo: string): {python: string, script: string, cwd: string}` — 앱: `<resources>/python/bin/python3`,
    `<resources>/studio/tools/studio_server.py`; 개발: `<repo>/.venv/bin/python`, `<repo>/tools/studio_server.py`.
  - `isStudioUrl(url: string, port: number): boolean` — `http://127.0.0.1:<port>/`로 시작하는가(아니면 기본 브라우저로 연다).
  - `killTree(pid: number): Promise<void>` — 프로세스 그룹에 SIGTERM, 3초 뒤 남으면 SIGKILL.
- `main.js`: 단일 인스턴스(두 번째 실행은 첫 창을 앞으로), `starting.html`을 먼저 보이고, 서버를 `detached: true`(자기 프로세스 그룹)로 띄워 stdout/stderr를
  `~/Library/Logs/Avatar Studio/server.log`에 덧붙이고, `/viewer.html`이 답하면 창이 그 주소를 연다. 서버 프로세스의 `exit`가 오면(앱이 끝내는 중이 아니면)
  `stopped.html`(로그 경로, 「다시 시작」). `os.execv`는 `exit`를 내지 않으므로 전환은 그대로 지나간다. 창을 닫으면 `killTree` 뒤 앱 종료.
  `will-download`는 저장 창, 스튜디오 밖 주소와 `window.open`은 `shell.openExternal`. 「Avatar Studio 정보」에 앱 버전.
  개발 실행: `cd app && npm start`(저장소의 `.venv`와 소스로 띄움, 데이터는 같은 `~/Library/Application Support/Avatar Studio`가 아니라 `app/build/dev-data`).

- [ ] **Step 1: 실패하는 시험** — `app/test/lib.test.js`(node:test): `freePort`가 쓰이는 포트를 피함, `serverEnv`의 네 값(공백 · 한글 홈 경로 그대로),
  `pythonCommand` 두 모드, `isStudioUrl`(다른 포트 · 다른 호스트 · `file:` 거절), `killTree`가 `sh -c 'sleep 60 & sleep 60'`으로 띄운 그룹의 모든 프로세스를 끝냄.
- [ ] **Step 2: 실패 확인** — `cd app && npm test`
- [ ] **Step 3: 구현** — Electron과 electron-builder는 구현 시점의 안정 버전을 정확한 버전으로 고정(`^` 없이), 잠금 파일 커밋.
- [ ] **Step 4: 통과 확인** — `cd app && npm test`; 수동: `cd app && npm start`로 창이 뜨고 카탈로그 불러오기 화면, 창 닫으면 `pgrep -f studio_server.py`가 비어 있음(보고서에 결과)
- [ ] **Step 5: 커밋** — `App: an Electron window runs the studio server from its own Python and stops it with every job when it closes`

### Task 7: 빌드 · 확인 스크립트

**Files:**
- Create: `app/build.sh`, `app/verify.sh`, `app/python.lock`(python-build-standalone 릴리스 주소와 sha256), `app/electron-builder.yml`(또는 `package.json`의 `build`)
- Modify: `app/package.json`(빌드 스크립트)

**Interfaces:**
- Consumes: Task 6의 `app/`, 저장소의 `requirements.txt`.
- Produces: `./app/build.sh [--dirty]` → `dist/Avatar Studio-<버전>.dmg`; `./app/verify.sh <app 경로>` → 0/1.

- [ ] **Step 1: `app/verify.sh` 먼저** — 주어진 `.app`에 대해: (a) `codesign --verify --deep --strict`, (b) 안의 Python으로 `import numpy, scipy, cv2, PIL, resvg_py,
  rlottie_python, svgpathtools, pathops, anthropic`, (c) 그 Python으로 안의 서버를 임시 데이터 · 내보내기 폴더와 `AVATAR_APP=1`로 띄워 `/viewer.html`, `/app-mode.js`(버전이 들어 있음),
  `/api/catalogs`가 200, (d) 앱 묶음 안에 `.env.local` · `catalogs/` · `build/` · `user_motions/` · `sets/` · `output/` · `__pycache__` · `node_modules/puppeteer*`가 없음,
  (e) 앱 묶음의 크기를 출력. 지금은 앱이 없으니 실패하는 것을 본다.
- [ ] **Step 2: `app/build.sh`** — 순서: 작업 트리 깨끗한지(아니면 `--dirty` 없을 때 멈춤) → 버전 계산 → `python.lock`의 배포본을 `app/build/`에 받아 sha256 확인(이미 있으면 재사용) →
  그 Python에 `pip install -r requirements.txt`(arm64 휠만: `--only-binary=:all:`) → `git ls-files`에서 앱에 넣을 소스만 `app/build/studio/`로 복사(남는 탭이 import · 실행하는 것:
  `pipeline/`, `tools/studio_server.py`와 그것이 import · 실행하는 `tools/*.py`, `catalog/`의 화면 · 설정 · 시작 설정, `tests/fixtures/catalog`는 서버가 읽지 않으면 빼기 —
  Task 3 시험과 `verify.sh`가 통과하는 최소로) → `.pyc` 지우기 → electron-builder로 arm64 `.app`(`LSMinimumSystemVersion` 14.0, `extraResources`로 `python/` · `studio/`) →
  안의 모든 Mach-O를 `codesign --force -s -`로 서명(안쪽부터, 마지막에 앱) → `.dmg`(응용 프로그램 폴더 바로가기 포함) → `verify.sh`.
- [ ] **Step 3: 돌리기** — `./app/build.sh` 끝까지, `verify.sh` 0. `.dmg` 크기와 앱 크기를 보고서에 적는다.
- [ ] **Step 4: 커밋** — `App: one script builds the arm64 dmg with its own Python and packages, signs it ad hoc and checks what went in`

### Task 8: 문서와 마무리

**Files:**
- Create: `docs/studio-app.md`
- Modify: `CLAUDE.md`(공통 「확인 방법」에 앱 빌드 명령 한 줄, 저장소 뿌리에 쓰는 새 코드는 `app_paths`를 거친다는 규칙 한 줄), `docs/catalog-versions.md`(데이터 폴더가 있을 때 `catalogs/`의 위치 한 줄),
  `docs/motion-creator.md`(Claude Code 찾는 순서 한 줄)

- [ ] **Step 1: `docs/studio-app.md`** — 디자이너용(설치, 처음 열 때 「그래도 열기」와 막혔을 때 `xattr -dr com.apple.quarantine "/Applications/Avatar Studio.app"`, 데이터 · 내보내기 · 로그 위치,
  새 버전 설치, 앱과 작업 지우기, 작업 내보내기, 문제를 말할 때 알려 줄 것: 앱 버전 · 로그) + 개발자용(빌드 · 확인 명령, 필요한 Node 버전, 앱에 넣는 소스 고르는 법, 앱 모드에서 막는 엔드포인트 목록,
  작업 내보내기 zip의 파일이 저장소의 어느 파일에 대응하는지).
- [ ] **Step 2: 전체 시험** — `.venv/bin/python -m pytest tests/ -q`, `cd app && npm test`
- [ ] **Step 3: 커밋** — `Docs: how designers install and use the studio app, and how developers build it`
