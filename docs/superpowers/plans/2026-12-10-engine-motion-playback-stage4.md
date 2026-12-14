# 엔진 모션 재생 4단계: 릴리즈한 디자이너 모션 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 디자이너가 모션 탭에서 「릴리즈에 넣기」를 누른 디자이너 모션(새 그림 없는 것)이 엔진 묶음(`motions/u_<이름>.json`, `"source": "user"`)에 들어가 앱 엔진이 이름으로 재생한다.

**Architecture:** 릴리즈 표시는 디자이너 모션 파일 안의 `"release": true` 한 칸이다(`pipeline/user_motions.py`). `engine_bundle.py`는 `--all`/`--items`로 묶음을 만들 때 그 맥의 디자이너 모션 폴더에서 릴리즈 표시된 것을 읽어 코드 모션과 같은 방법(`motion_clips`)으로 넣는다. 기준 파일(`engine/scripts/fixtures.sh`)은 실제 폴더 대신 `tests/fixtures/user_motions/`를 읽어, 엔진 시험이 디자이너 모션 하나를 코드 모션과 똑같이 비교한다. 엔진(Rust)은 이미 `source: "user"`를 읽으므로 로직을 바꾸지 않는다.

**Tech Stack:** Python 3(pipeline, tools, pytest), 바닐라 JS(스튜디오), Rust(엔진 시험의 개수만)

**Spec:** `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md` 설계 4절. 이 계획은 사용자 결정(2026-12-10)으로 4절의 `--user-motions DIR` 인자를 **릴리즈 표시 방식**으로 바꾼다. Task 2에서 설계 문서 4절도 이 방식으로 고친다.

## Global Constraints

- 디자이너 모션 이름은 이미 `u_`로 시작한다(`user_motions.NAME`). 묶음 파일은 `motions/<이름>.json`이다(`u_`를 한 번 더 붙이지 않는다).
- 시험·전체 점검·기준 파일은 실제 `user_motions/`를 보지 않는다. 시험은 `tests/conftest.py`의 빈 폴더(`AVATAR_USER_MOTIONS_DIR`), 기준 파일은 `tests/fixtures/user_motions/`만 읽는다.
- 새 그림이 있는 모션(`Motion.graphics`가 비어 있지 않음)은 5단계 전까지 묶음에 넣지 않는다. 문구는 하나로 쓴다: `새 그림이 있는 모션은 아직 엔진에 넣을 수 없습니다`.
- 코드 모션 묶음 내용(`motions/<코드 모션>.json`, 아이템 팩, 헤어)은 바이트까지 그대로다. 디자이너 모션이 없으면 manifest도 지금과 같다.
- 파이프라인(`engine_bundle.py`)을 고치면 `engine/scripts/fixtures.sh` → `cd engine && cargo test --release`를 돌린다. 허용 오차를 넓히거나 경우를 빼서 통과시키지 않는다.
- 화면 문구는 한국어, 서버가 준 글은 `esc`/`textContent`로만 넣는다.
- 커밋 제목은 바뀐 동작을 영어 문장으로 쓴다. 커밋 끝에 저장소 규칙의 Co-Authored-By/Claude-Session 줄을 붙인다. 푸시하지 않는다.
- `docs/engine-app-guide.md`는 7단계에서 고친다(이 계획에서 건드리지 않는다).

## Review Focus

1. 릴리즈한 모션을 디자이너가 「편집」으로 다시 저장(덮어쓰기)하면 릴리즈 표시가 남아야 한다. 새로 저장한 모션에 새 그림이 생겼으면 표시가 빠져야 한다 — Task 1 `test_saving_again_keeps_the_release_unless_it_draws`.
2. 파일에 손으로 `"release": "yes"`처럼 참이 아닌 값이 있거나 새 그림이 있는데 `release: true`인 파일(다른 맥에서 가져옴, 손으로 고침)은 묶음에 들어가지 않고, 묶음 만들기는 멈추지 않는다 — Task 1 `test_released_leaves_out_what_draws_and_what_is_not_true`.
3. 릴리즈한 모션을 휴지통으로 옮기면 묶음에서 빠지고, 복구하면 표시가 돌아온다 — Task 1 `test_a_trashed_motion_is_not_released_and_comes_back_released`.
4. 디자이너 모션이 하나도 없을 때 `--all` 묶음의 manifest가 지금과 같다(`source`가 모두 `code`) — Task 2 `test_without_released_motions_the_bundle_is_the_codes`.
5. 30fps가 아닌 디자이너 모션(옛 파일)은 그 모션만 빠지고 이유가 로그에 남는다 — Task 1 `released`가 `motion_clips`의 fps 검사와 같은 문구로 뺀다, Task 1 `test_released_leaves_out_a_motion_not_at_30_fps`.

---

### Task 1: 디자이너 모션의 릴리즈 표시 (`user_motions.py`)

**Files:**
- Modify: `pipeline/user_motions.py` (모듈 docstring, `save`, `import_`, 새 함수 둘)
- Test: `tests/test_user_motions.py`

**Interfaces:**
- Produces:
  - `RELEASE_GRAPHICS = "새 그림이 있는 모션은 아직 엔진에 넣을 수 없습니다"`
  - `RELEASE_FPS = 30` (엔진 모션의 fps: `engine_bundle.MOTION_FPS`와 같은 값. `user_motions`는 `engine_bundle`을 import하지 않는다)
  - `set_release(name: str, on: bool) -> dict` — 파일의 `"release"`를 `on`으로 바꿔 쓰고 레코드를 돌려준다. `on`이 참이고 모션에 그림이 있으면 `ValueError(RELEASE_GRAPHICS)`, 없는 이름은 `ValueError(f"{name}: 그런 모션이 없습니다")`. `on`이 거짓이면 `"release"` 칸을 지운다(표시 없는 파일은 지금과 같은 JSON).
  - `released(folder: Path | None = None) -> tuple[dict[str, Motion], dict[str, str]]` — (`{이름: Motion}` 이름순, `{이름: 뺀 이유}`). `folder`가 없으면 그때의 `USER_MOTIONS_DIR`. `"release"`가 `True`(bool)인 파일만 본다. 그림이 있으면 `RELEASE_GRAPHICS`, fps가 30이 아니면 `f"{fps} fps (엔진의 모션은 30 fps)"`, 읽을 수 없으면 `load_all`의 이유로 뺀다. 출력하지 않는다(부르는 쪽이 로그를 쓴다).
  - `save(..., release=None)` — 키워드 인자 추가. `None`: 같은 이름의 기존 파일의 표시를 이어받는다(`created`와 같은 방식). 저장하는 모션에 그림이 있으면 표시를 남기지 않는다.

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_user_motions.py`, 기존 `hungry()`·`example_edit`·`flame`·`from_rest`를 쓴다. 각 시험은 `monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)`)

```python
def test_a_motion_is_released_and_taken_back(tmp_path, monkeypatch):
    # set_release(on) -> released()에 있음, 레코드 "release" is True; set_release(off) -> 없음, 파일에 "release" 키 없음
def test_a_motion_that_draws_is_not_released(...):
    # 그림 있는 모션(기존 시험의 flame 그림 모션 만드는 방법) set_release(name, True) -> ValueError 문구 == RELEASE_GRAPHICS
def test_saving_again_keeps_the_release_unless_it_draws(...):
    # save -> set_release(True) -> 같은 이름으로 save(그림 없음) -> released에 있음
    # -> 같은 이름으로 그림 있는 모션 save -> 파일에 "release" 없음
def test_released_leaves_out_what_draws_and_what_is_not_true(...):
    # 파일을 직접 써서: 그림 있는 레코드 + "release": True -> left[name] == RELEASE_GRAPHICS
    # "release": "yes" -> 둘 다(motions, left)에 없음
def test_released_leaves_out_a_motion_not_at_30_fps(...):
    # dataclasses.replace(hungry(), fps=24) 저장 + release -> left[name] == "24 fps (엔진의 모션은 30 fps)"
def test_released_reads_the_folder_it_is_given(tmp_path, monkeypatch):
    # USER_MOTIONS_DIR은 빈 폴더, 다른 폴더에 저장한 릴리즈 모션 -> released(other)에만 있음
def test_a_trashed_motion_is_not_released_and_comes_back_released(...):
    # release -> trash -> released() 빔 -> restore -> released()에 있음
def test_an_import_keeps_the_release(...):
    # export(릴리즈한 것) -> 다른 폴더로 바꾼 뒤 import_ -> released()에 있음
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_user_motions.py -k "release" -v`
Expected: FAIL (`AttributeError: module 'user_motions' has no attribute 'set_release'` 등)

- [ ] **Step 3: 구현한다**

`save`는 기존 파일에서 `created`를 읽는 곳에서 `release`도 읽는다(`release is None`일 때). 레코드에 `"release": True`는 참이고 `motion.graphics`가 비었을 때만 넣는다. `import_`는 `release=data.get("release") is True`를 `save`에 넘긴다. `set_release`는 `_read` → 모션 확인 → `_write_atomic`. 모듈 docstring의 형식 줄에 `release`를, 「engine bundle never sees them」 문장을 「엔진 묶음은 릴리즈 표시된 것만 넣는다(`released`)」로 고친다.

- [ ] **Step 4: 통과를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_user_motions.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 커밋**

```bash
git add pipeline/user_motions.py tests/test_user_motions.py
git commit -m "Designer motions: a motion can be marked for release, kept over a save, refused while it draws"
```

---

### Task 2: 엔진 묶음에 릴리즈한 디자이너 모션 넣기 + 기준 파일

**Files:**
- Create: `tools/user_motion_fixtures.py` (시험용 디자이너 모션 파일 만들기, 한 번 쓰고 다시 쓸 때만 실행)
- Create: `tests/fixtures/user_motions/u_fixture_hungry.json` (그림 없음, `release: true`), `u_fixture_flame.json` (그림 있음, `release: true` → 빠짐), `u_fixture_kept.json` (그림 없음, 표시 없음 → 빠짐)
- Modify: `pipeline/engine_bundle.py` (`write_bundle`, `motion_fixtures`, `motion_picks`, `hair_fixtures`, `write_fixtures`, `export`, `main`, 모듈 docstring)
- Modify: `engine/core/tests/motion.rs` (`the_engine_lists_the_bundles_motions`: 37 → 38, `source` 확인)
- Modify: `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md` 4절, `engine/README.md`(묶음 형식 4의 motions 설명), `CLAUDE.md`(모션 만들기 첫 규칙, 실시간 엔진 절의 fixtures 대상에 `tests/fixtures/user_motions/`)
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Consumes: `user_motions.released(folder=None) -> (dict[str, Motion], dict[str, str])`
- Produces:
  - `USER_FIXTURES = ROOT / "tests" / "fixtures" / "user_motions"`
  - `write_bundle(..., motions=(), user=None, hair=True)` — `user`: `{이름: Motion}`. manifest `motions[이름] = {"file": f"motions/{이름}.json", "sha256", "frames", "source": "user"}`. 코드 모션 뒤에 쓴다.
  - `motion_fixtures(out, motions=CODE_MOTIONS, fades=None, user=None)`, `motion_picks(out, motions=CODE_MOTIONS, fades=None, user=None)`, `hair_fixtures(..., user=None)` — `user`의 모션도 코드 모션과 같은 파일(`motions/<이름>__<type>.frames.json`, `<이름>.fade.json`, picks, `hair/motion__<이름>__<combo>.json`)을 쓴다. 이름으로 모션을 찾는 곳은 `_bundle_motion(name, user) -> Motion` 하나(`user`에 있으면 그것, 아니면 `code_motion`).
  - `export(catalog, keys, out, motions=CODE_MOTIONS, user=None)` — `print`에 `  designer motions: <이름, ...>`(없으면 `none`)과 뺀 것마다 `  left out: <이름>: <이유>`.

- [ ] **Step 1: 시험용 모션 파일을 만든다**

`tools/user_motion_fixtures.py`: `AVATAR_USER_MOTIONS_DIR`을 `tests/fixtures/user_motions`로 두고 `user_motions.save`로 세 파일을 쓴다. 모션은 `catalog/motion_create_examples.json`의 `hungry` 예시(`tests/test_user_motions.example_edit`와 같은 방법)로 `motion_edit.build`, 그림 모션은 `tests/motion_graphics_samples.flame()`을 편집 층의 `graphics`에 넣어 만든다. `created`는 `"2026-12-10T00:00:00+00:00"`로 고정해 다시 실행해도 같은 파일이 된다. `u_fixture_flame`의 `release: true`는 `set_release`가 거절하므로 파일에 직접 쓴다(손으로 고친 파일을 흉내 냄).

Run: `.venv/bin/python tools/user_motion_fixtures.py && git status --short tests/fixtures/user_motions`
Expected: 세 파일이 새로 생김. 두 번 실행해도 `git diff`가 비어 있음.

- [ ] **Step 2: 실패하는 시험을 쓴다** (`tests/test_engine_bundle.py`)

```python
def test_a_released_designer_motion_is_in_the_bundle_as_the_users(tmp_path):
    user, left = user_motions.released(engine_bundle.USER_FIXTURES)
    assert list(user) == ["u_fixture_hungry"]
    assert left == {"u_fixture_flame": user_motions.RELEASE_GRAPHICS}
    manifest = engine_bundle.write_bundle(Catalog(), ["base/-"], tmp_path, motions=("smile",), user=user, hair=False)
    assert manifest["motions"]["u_fixture_hungry"]["source"] == "user"
    assert manifest["motions"]["smile"]["source"] == "code"
    clip = json.loads((tmp_path / "motions" / "u_fixture_hungry.json").read_text())
    assert clip == json.loads(json.dumps(engine_bundle.motion_clips(user["u_fixture_hungry"])))

def test_without_released_motions_the_bundle_is_the_codes(tmp_path):
    # write_bundle(..., motions=("smile",), user=None)와 user={}의 manifest·파일 목록이 같고 "source"가 모두 "code"

def test_the_fixtures_play_the_released_fixture_motion(tmp_path):
    # engine_bundle.motion_fixtures(tmp_path, motions=("smile",), user=user) 뒤
    # tmp_path/"motions"/"u_fixture_hungry__human.frames.json" 있음, picks.json에 "u_fixture_hungry" 있음
```

- [ ] **Step 3: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -k "designer or released or without_released" -v`
Expected: FAIL (`AttributeError: ... USER_FIXTURES` / `unexpected keyword argument 'user'`)

- [ ] **Step 4: 구현한다**

`write_fixtures`는 `user, _ = user_motions.released(USER_FIXTURES)`를 `write_bundle`, `motion_fixtures`, `hair_fixtures`에 넘긴다. `main`의 `--all`/`--items` 경로는 `user_motions.released()`(그 맥의 폴더)를 `export`에 넘긴다. `--motions`는 지금처럼 코드 모션만 고른다(help 문구 그대로).

- [ ] **Step 5: 파이썬 시험 통과를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py tests/test_user_motions.py -v`
Expected: 모두 PASS

- [ ] **Step 6: 기준 파일을 다시 만들고 엔진 시험의 개수를 고친다**

`engine/core/tests/motion.rs`의 `the_engine_lists_the_bundles_motions`에서 `37`을 `38`로 바꾸고, `manifest["motions"]["u_fixture_hungry"]["source"] == "user"`와 `u_fixture_flame`·`u_fixture_kept`가 없음을 확인하는 줄을 더한다. 이 숫자 변경은 기준 파일에 시험용 디자이너 모션 하나를 더한 결과다(허용 오차 변경 아님).

Run: `engine/scripts/fixtures.sh` 뒤 `cd engine && cargo test --release 2>&1 | tail -30`
Expected: 모두 PASS. `every_frame_of_the_motions_is_the_pipelines`, `every_clip_of_every_motion_type_is_the_pipelines`, 모션 그림 비교, `hair.rs`가 `u_fixture_hungry`도 비교함(`grep -c u_fixture_hungry engine/fixtures/out/motions/picks.json`이 0보다 큼). `sources.json`에 `tests/fixtures/user_motions/u_fixture_hungry.json`이 있음.

- [ ] **Step 7: 문서를 고친다**

- 설계 문서 4절: `--user-motions DIR` 문단을 「모션 파일의 `release` 표시, 모션 탭에서 넣고 뺌, `--all`/`--items`는 그 맥의 릴리즈한 모션을 넣음, 기준 파일은 `tests/fixtures/user_motions/`, 새 그림 있는 것은 빼고 로그」로 바꾸고 결정 날짜(2026-12-10)를 적는다. 가져온 Lottie 베이스 문단은 「저장된 디자이너 모션은 언제나 일반 `Motion`이라(`studio_server`가 `import:` 베이스를 `None`으로 저장) 따로 다루지 않는다」로 바꾼다.
- `CLAUDE.md` 모션 만들기 첫 규칙: 「엔진 묶음에는 들어가지 않는다」 → 「엔진 묶음에는 모션 탭에서 릴리즈에 넣은 것(새 그림 없는 것)만 들어간다(`user_motions.released`). 기준 파일은 `tests/fixtures/user_motions/`만 읽는다」. 실시간 엔진 절의 fixtures 대상 목록에 `tests/fixtures/user_motions/`(`tools/user_motion_fixtures.py`)를 더한다.
- `engine/README.md` 묶음 형식 4의 motions 설명에 `source: "user"`는 릴리즈한 디자이너 모션이라고 적는다.

- [ ] **Step 8: 커밋**

```bash
git add tools/user_motion_fixtures.py tests/fixtures/user_motions pipeline/engine_bundle.py tests/test_engine_bundle.py engine/core/tests/motion.rs docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md engine/README.md CLAUDE.md
git commit -m "Engine bundle: the designer motions marked for release go in as the user's, and the engine is tested on one"
```
(`engine/fixtures/out/`은 git에서 빠져 있다: 커밋하지 않는다.)

---

### Task 3: 모션 탭 「릴리즈에 넣기 / 빼기」와 배지

**Files:**
- Modify: `tools/studio_server.py` (`user_motion_action`에 `"release"` 액션, 모듈 docstring의 POST /api/user-motions 줄)
- Modify: `pipeline/catalog_rig.py` (`store_info`: 디자이너 모션에 `"release": true`, 그림이 있으면 `"graphics": true`. 없는 경우 키를 넣지 않는다)
- Modify: `catalog/viewer.html` (아래 바 단추 `btn-motion-release`, 배지 CSS `.card .release`)
- Modify: `catalog/studio/motion.js` (`renderMotionActions`, `renderMotionCards`, 단추 처리)
- Modify: `docs/motion-creator.md` (모션 탭 절에 릴리즈 단추·배지·새 그림 제한)
- Test: `tests/test_studio_server.py`, `tests/test_user_motions.py`(store_info)

**Interfaces:**
- Consumes: `user_motions.set_release(name, on)`, `user_motions.RELEASE_GRAPHICS`
- Produces:
  - `POST /api/user-motions {"action": "release", "name": "u_...", "on": bool}` → `{"name", "release": bool}`. `on`이 bool이 아니면 `ValueError("on은 true 또는 false여야 합니다")`, 코드 모션 이름이면 `ValueError("스튜디오에서 만든 모션(u_로 시작)만 릴리즈에 넣을 수 있습니다")`. `user_motions_lock` 안에서 한다.
  - `store_info()["motions"][name]`의 `"release"`, `"graphics"` 칸

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
# tests/test_studio_server.py (기존 user_motion_action 시험과 같은 준비: USER_MOTIONS_DIR을 tmp로)
def test_a_designer_motion_is_released_from_the_motion_tab(...):
    # save 후 user_motion_action({"action": "release", "name": n, "on": True}) == {"name": n, "release": True}
    # store_info()["motions"][n]["release"] is True; on False 뒤 "release" 키 없음
def test_release_is_refused_for_a_code_motion_a_drawing_one_and_a_bad_on(...):
    # "smile" -> ValueError; 그림 모션 -> str(e) == RELEASE_GRAPHICS; "on": "yes" -> ValueError
# tests/test_user_motions.py
def test_store_info_says_which_motions_draw(...):
    # 그림 모션 store_info()["motions"][n]["graphics"] is True, 코드 모션에는 "graphics"·"release" 키 없음
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_studio_server.py tests/test_user_motions.py -k "release or draw" -v`
Expected: FAIL (`action은 ... 중 하나여야 합니다`, KeyError `release`)

- [ ] **Step 3: 서버와 store_info를 구현한다**

`user_motion_action`의 마지막 거절 문구에 `"release"`를 더한다. `store_info`는 `user_motions.released()`를 부르지 않고 레코드 표시를 읽는다: `user_motions.labels()`처럼 레코드만 읽는 `user_motions.release_marks() -> set[str]`(표시가 `True`인 이름)를 Task 1 파일에 더하고 시험 하나(`test_release_marks_reads_the_records`)를 같이 쓴다.

- [ ] **Step 4: 통과를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_studio_server.py tests/test_user_motions.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 화면을 만든다**

- 아래 바: `편집`과 `삭제` 사이에 `<button type="button" id="btn-motion-release">릴리즈에 넣기</button>`. `renderMotionActions`에서 코드 모션이면 `hidden`. 디자이너 모션이면 `info.release`에 따라 「릴리즈에 넣기」/「릴리즈에서 빼기」. `info.graphics`이고 표시가 없으면 `disabled`, `title`은 `새 그림이 있는 모션은 아직 엔진에 넣을 수 없습니다`. 그 밖의 title: 넣기 「앱 엔진 패키지에 이 모션을 넣습니다(패키지 탭에서 만들 때)」, 빼기 「앱 엔진 패키지에서 이 모션을 뺍니다」.
- 누르면 `userMotionsPost({action: "release", name, on})` → `refreshManifest()` → `renderMotion()` → toast `'<라벨>'을 릴리즈에 넣었습니다` / `뺐습니다`. 실패는 `toast("바꾸지 못했습니다: " + e.message)`.
- 카드 배지: `info.release`이면 `thumbwrap`에 `<span class="release">릴리즈</span>`(`.need`와 겹치지 않게 오른쪽 위). 색은 기존 `.need` 배지의 규칙을 따르되 구별되는 색(테마 변수)으로 한다.

- [ ] **Step 6: 화면 시험과 문서**

`tests/viewer_motion_actions.js`(실제 페이지, `tests/test_viewer.py` 516행 근처에서 디자이너 모션 하나로 돈다)에 더한다: 코드 모션을 고르면 `#btn-motion-release`가 숨음, 디자이너 모션을 고르면 「릴리즈에 넣기」 → 누르면 「릴리즈에서 빼기」와 카드의 `.release` 배지 → 다시 누르면 배지 없음.
먼저 이 부분을 쓰고 Step 5 전에 실패를 본다(TDD 순서: Step 5의 화면 코드보다 먼저 쓴다).

Run: `.venv/bin/python -m pytest tests/test_viewer.py -k motion_actions -v`
Expected: PASS. 화면 모양은 사용자가 `./studio.sh --open`으로 본다(스크린샷으로 확인하지 않는다).

`docs/motion-creator.md` 모션 탭 절에 한 문단을 더한다.

- [ ] **Step 7: 커밋**

```bash
git add tools/studio_server.py pipeline/catalog_rig.py pipeline/user_motions.py catalog/viewer.html catalog/studio/motion.js docs/motion-creator.md tests/test_studio_server.py tests/test_user_motions.py tests/viewer_motion_actions.js
git commit -m "Motion tab: a designer motion is put into the release or taken out from its bar, and its card says so"
```

---

### Task 4: 패키지 탭에 들어갈·들어간 디자이너 모션 보이기

**Files:**
- Modify: `tools/engine_package.py` (`info`, `run`)
- Modify: `catalog/studio/package.js` (`renderPackageTab`)
- Modify: `catalog/viewer.html` (패키지 탭에 `<div class="note" id="package-user-motions"></div>`, 만들기 단추 위)
- Test: `tests/test_engine_package.py`

**Interfaces:**
- Consumes: `user_motions.released()`, `user_motions.labels()`
- Produces:
  - `info()["released"]`: `[{"name", "label"}]` 지금 넣을 디자이너 모션(이름순), `info()["leftOut"]`: `[{"name", "label", "why"}]` 표시는 있지만 빠질 것
  - `package.json`의 플랫폼마다 `"userMotions": [이름, ...]`(묶음 manifest에서 `source == "user"`인 이름)

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_the_package_tab_lists_the_released_designer_motions(tmp_path, monkeypatch):
    # USER_MOTIONS_DIR을 tmp로, 릴리즈한 모션 하나 + 그림 모션(파일에 직접 release) 하나
    # info()["released"] == [{"name": n, "label": "배고픔"}]
    # info()["leftOut"] == [{"name": g, "label": ..., "why": user_motions.RELEASE_GRAPHICS}]
def test_the_package_notes_the_designer_motions_it_holds(...):
    # 기존 run 시험의 준비(명령을 가짜로 바꾸는 방식)로 BUNDLE/manifest.json에 source user 하나를 둔 뒤
    # run(...)["platforms"][p]["userMotions"] == [n]
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_engine_package.py -k "designer" -v`
Expected: FAIL (KeyError `released` / `userMotions`)

- [ ] **Step 3: 구현한다**

`engine_package`는 `pipeline`을 `sys.path`에 두는 기존 방식으로 `user_motions`를 import한다. 화면: `package-user-motions`에 「엔진에 넣을 디자이너 모션 N개: 라벨, 라벨」(없으면 「엔진에 넣을 디자이너 모션이 없습니다. 모션 탭에서 릴리즈에 넣으세요」), `leftOut`이 있으면 「빠지는 모션: 라벨(이유)」. 플랫폼 결과의 `about`에 `디자이너 모션 N개`를 더한다. 글은 `esc`로만.

`tests/viewer_package_tab.js`(실제 페이지, `tests/test_engine_package.py` 306행 근처)에 `#package-user-motions`가 서버가 준 목록의 라벨을 보이는지 더한다.

- [ ] **Step 4: 통과를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_engine_package.py tests/test_studio_server.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 전체 시험**

Run: `.venv/bin/python -m pytest tests/ -q -x 2>&1 | tail -5` 그리고 `cd engine && cargo test --release 2>&1 | tail -5`
Expected: 모두 PASS

- [ ] **Step 6: 커밋**

```bash
git add tools/engine_package.py catalog/studio/package.js catalog/viewer.html tests/test_engine_package.py tests/viewer_package_tab.js
git commit -m "Package tab: it lists the designer motions the bundle will hold and those left out, and notes what went in"
```

---

## 확인(사용자)

- `./studio.sh --open` → 모션 탭에서 디자이너 모션 카드 → 「릴리즈에 넣기」 → 배지 확인. 새 그림 있는 모션은 단추가 막힘.
- 패키지 탭에서 목록 확인 후 만들기 → 결과에 「디자이너 모션 N개」.
