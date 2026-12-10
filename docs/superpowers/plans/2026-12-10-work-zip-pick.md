# 작업 zip 고르기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 작업 내보내기에서 담을 모션(하나씩)·묶음을 고르고, 작업 가져오기에서 모션을 하나씩 고르며 같은 이름은 사본 / 내 것을 대체 / 가져오지 않음 중에서 고른다.

**Architecture:** 서버(`tools/studio_server.py`)의 `export_work`·`work_import_plan`·`work_import_apply`에 고른 것을 받는 칸을 더한다. 칸을 보내지 않으면 지금과 같다. 화면(`catalog/studio/work.js`, `catalog/viewer.html`)은 내보내기 전에 고르는 창을 열고, 가져오기 창의 모션 묶음을 한 줄씩 보인다.

**Tech Stack:** Python 3 (pytest), 브라우저 JS (puppeteer 화면 시험 `tests/viewer_work.js`).

**Spec:** `docs/superpowers/specs/2026-12-10-work-zip-pick-design.md`

## Global Constraints

- 칸을 보내지 않는 요청은 지금처럼 동작한다(전부 내보냄 / 새 것과 사본을 모두 들여옴).
- 같은 이름 모션의 기본 선택은 「사본으로 추가」.
- 대체는 확인 창을 거치고, 내 모션은 `user_motions.trash`로 휴지통에 옮긴다. 릴리즈 표시는 내 모션의 것을 이어받는다.
- 대체한 모션의 아이템 조각은 모션 탭의 삭제와 같은 삭제 작업(`new_job(items, [name], False, label, "delete")`)으로 지운다.
- 화면의 글은 `textContent`로만 넣는다. 서버는 모르는 이름·형식이 틀린 목록을 400(ValueError, 한국어)으로 거절한다.
- 아이템 설정 · 모션 타입 · 세트는 묶음 단위로만 고른다(내보내기). 가져오기에서는 지금과 같다.
- `docs/studio-app.md` 8절을 함께 고친다.

## Review Focus

1. 휴지통으로 옮길 수 없는 내 모션(파일이 깨짐: plan에서 `here = {}`)에 「대체」를 보냄 → 400, 아무것도 쓰지 않음. (Task 2 시험)
2. 상태가 `copy`가 아닌 모션(`new`/`same`/`skip`)을 `replace`로 보냄 → 400. (Task 2 시험)
3. 같은 키를 `skip`과 `replace`에 함께 보냄 → 400. (Task 2 시험)
4. 내보낼 모션 이름에 `../x` 같은 경로·없는 이름 → 400, zip을 만들지 않음. (Task 1 시험)
5. 휴지통에 있는 모션 이름을 내보내기로 고름 → 없는 이름과 같이 400. (Task 1 시험)

---

### Task 1: 서버 — 내보낼 것을 고르기

**Files:**
- Modify: `tools/studio_server.py` (`work_files` 근처, `export_work`, POST 라우팅 `"/api/export/work": lambda body: export_work()`, GET 라우팅 `/api/export/recent` 옆, 맨 위 API 설명 193행 부근)
- Test: `tests/test_work_export.py`

**Interfaces:**
- Produces:
  - `work_export_list() -> {"motions": [{"name", "label"}], "groups": {"catalog": bool, "types": bool, "sets": int}}` — GET `/api/export/work`. `motions`는 `work_files`가 담을 모션 순서 그대로, `label`은 파일의 `label`(읽을 수 없거나 없으면 `""`). `catalog`는 `catalog/` 파일이 하나라도 있는지, `types`는 `settings/motion_types.json`이 있는지, `sets`는 세트 수.
  - `export_work(today=None, pick=None)` — `pick`: `None`(전부) 또는 `{"motions": [이름], "groups": ["catalog" | "types" | "sets"]}`. POST 본문에 `motions`나 `groups`가 있으면 `pick`으로 넘긴다(라우팅 람다 `lambda body: export_work(pick=work_pick(body))`).
  - `work_pick(body) -> dict | None` — 둘 다 없으면 None. `motions`/`groups`는 문자열 목록이어야 하고(아니면 `"motions: 모션 이름의 목록이어야 합니다"` / `"groups: catalog, types, sets 중에서 고른 목록이어야 합니다"`), 둘 다 비면 `"내보낼 것을 하나 이상 고르세요"`.
  - 고른 모션 이름이 `work_files`의 `user_motions/<이름>.json`에 없으면 `"<이름>: 내보낼 수 있는 모션이 아닙니다"`(이름은 `user_motions.is_user_name`을 통과할 때만 그대로 쓰고, 아니면 `"내보낼 수 있는 모션이 아닙니다"`만).

- [ ] **Step 1: 실패하는 시험 쓰기** (`work` 고정물 그대로)

```python
def test_the_export_holds_only_what_was_picked(work):
    made = studio_server.export_work(DAY, pick={"motions": ["u_nod"], "groups": ["sets"]})
    assert opened(work, made).namelist() == ["manifest.json", "user_motions/u_nod.json", "sets/couple.json", "sets/solo.json"]
    assert made["files"] == opened(work, made).namelist()

def test_no_pick_is_everything(work):
    assert studio_server.export_work(DAY, pick=None)["files"] == EVERYTHING

@pytest.mark.parametrize("body, said", [
    ({"motions": [], "groups": []}, "내보낼 것을 하나 이상 고르세요"),
    ({"motions": "u_nod"}, "motions: 모션 이름의 목록이어야 합니다"),
    ({"groups": ["keys"]}, "groups: catalog, types, sets 중에서 고른 목록이어야 합니다"),
    ({"motions": ["../x"]}, "내보낼 수 있는 모션이 아닙니다"),
    ({"motions": ["u_gone"]}, "u_gone: 내보낼 수 있는 모션이 아닙니다"),   # (in the trash)
    ({"motions": ["u_none"]}, "u_none: 내보낼 수 있는 모션이 아닙니다")])
def test_a_wrong_pick_is_refused_and_makes_no_zip(work, body, said):
    with pytest.raises(ValueError, match=re.escape(said)):
        studio_server.export_work(DAY, pick=studio_server.work_pick(body))
    assert not work["out"].exists() or not list(work["out"].glob("*.zip"))

def test_the_export_list_names_the_motions_and_the_groups(work):
    assert studio_server.work_export_list() == {
        "motions": [{"name": "u_hungry", "label": ""}, {"name": "u_nod", "label": ""}],
        "groups": {"catalog": True, "types": True, "sets": 2}}
```

(필요하면 `import re`.) 서버를 거치는 시험 하나: `server` 고정물로 `POST /api/export/work {"motions": ["u_nod"]}`가 200이고 zip에 `user_motions/u_nod.json`만 모션으로 든다(기존 `test_other_sites_cannot_export_work`의 요청 방식을 따른다).

- [ ] **Step 2: 실행해 실패 확인** — `.venv/bin/python -m pytest tests/test_work_export.py -q` → 새 시험이 `AttributeError`/`TypeError`로 실패.
- [ ] **Step 3: 구현** — `export_work`는 `work_files(version)`을 `pick`으로 거른다(접두사 `catalog/`→catalog, `settings/`→types, `sets/`→sets, `user_motions/<이름>.json`→고른 이름만). 검사는 zip 파일을 만들기 전에 한다.
- [ ] **Step 4: 실행해 통과 확인** — 같은 명령, 모두 통과.
- [ ] **Step 5: 커밋** — `Work export: what goes in is picked, a motion at a time` (+ 저장소의 Co-Authored-By · Claude-Session 줄)

### Task 2: 서버 — 가져올 모션을 고르고 대체하기

**Files:**
- Modify: `tools/studio_server.py` (`work_import_plan`의 모션 줄, `work_import_apply`, 맨 위 API 설명 205~214행)
- Test: `tests/test_work_import.py`

**Interfaces:**
- Produces:
  - 계획의 모션 항목: 상태가 `copy`이고 이 맥의 파일을 읽을 수 있으면 `"replaceable": True`, 이 맥 모션의 표시 이름 `"mine": "<label 또는 이름>"`을 더한다(읽을 수 없는 파일은 둘 다 없음).
  - `work_import_apply(body)` 본문에 `"skip": [키]`(`new`·`copy` 모션 중 들여오지 않을 것), `"replace": [키]`(`replaceable` 모션 중 대체할 것). 둘 다 `motion/` 키만 받는다. 형식이 틀리면 `"skip: 가져오지 않을 모션의 키 목록이어야 합니다"` / `"replace: 대체할 모션의 키 목록이어야 합니다"`; 목록에 있으나 그 상태가 아닌 키는 `"<키>: 가져오지 않을 수 있는 모션이 아닙니다"` / `"<키>: 대체할 수 있는 모션이 아닙니다"`; 두 목록에 같은 키는 `"<키>: 가져오지 않기와 대체를 함께 고를 수 없습니다"`. 검사는 무엇이든 쓰기 전에 한다.
  - 대체: `user_motions_lock` 안에서 내 표시(`name in user_motions.release_marks()`)를 기억 → `user_motions.trash(name)` → zip의 레코드를 같은 이름으로 저장(`user_motions.save(name, label, kind, motion, edit, request, base, release=기억한 표시)`; `check_import(record)`가 준 모션 사용). 매니페스트에서 그 모션이 있는 아이템이 있으면 `new_job(items, [name], False, f"가져온 모션으로 대체: {name}", "delete")`.
  - 답에 `"replaced": [{"name", "trashId"}]`, `"deleteJob"`(대체한 모션의 삭제 작업 요약 하나, 없으면 None: 대체가 여럿이면 아이템을 합쳐 작업 하나, 이름 목록은 대체한 모든 이름)을 더한다. `added["motion"]`은 대체도 센다.

- [ ] **Step 1: 실패하는 시험 쓰기** (`here` 고정물, `motion_record`, `work_zip` 그대로)

```python
def mine_and_theirs(here):
    record = motion_record()
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(json.dumps({**record, "label": "내 배고픔"}, ensure_ascii=False))
    return work_zip({"user_motions/u_hungry.json": record, "user_motions/u_nod.json": motion_record("u_nod", "끄덕")})

def test_the_plan_says_which_copies_can_replace_mine(here):
    plan = studio_server.work_import_check({"zip": mine_and_theirs(here)})
    entry = next(e for e in plan["entries"] if e["key"] == "motion/u_hungry")
    assert entry["state"] == "copy" and entry["replaceable"] is True and entry["mine"] == "내 배고픔"

def test_a_motion_skipped_does_not_come_in(here):
    zip64 = mine_and_theirs(here)
    (user_motions.USER_MOTIONS_DIR / "u_nod.json").unlink()      # (u_nod written by motion_record: new to this studio)
    got = studio_server.work_import_apply({"zip": zip64, "skip": ["motion/u_nod", "motion/u_hungry"]})
    assert got["added"]["motion"] == 0 and sorted(p.name for p in user_motions.USER_MOTIONS_DIR.glob("*.json")) == ["u_hungry.json"]

def test_a_replace_trashes_mine_keeps_my_mark_and_deletes_its_pieces(here, monkeypatch):
    zip64 = mine_and_theirs(here)
    user_motions.set_release("u_hungry", True)
    monkeypatch.setattr(studio_server.catalog_rig, "load_manifest",
                        lambda: {"items": {"face/face001": {"motions": {"u_hungry": {}}}}})
    got = studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
    saved = json.loads((user_motions.USER_MOTIONS_DIR / "u_hungry.json").read_text())
    assert saved["label"] == "배고픔" and saved["release"] is True
    assert [t["name"] for t in user_motions.trashed()] == ["u_hungry"]
    assert got["replaced"][0]["name"] == "u_hungry" and got["deleteJob"] is not None
    assert [("face", "face001")] in here["jobs"]
    assert not (user_motions.USER_MOTIONS_DIR / "u_hungry_2.json").exists()

@pytest.mark.parametrize("body, said", [
    ({"replace": ["motion/u_nod"]}, "motion/u_nod: 대체할 수 있는 모션이 아닙니다"),          # (new here)
    ({"skip": ["set/couple"]}, "set/couple: 가져오지 않을 수 있는 모션이 아닙니다"),
    ({"skip": ["motion/u_hungry"], "replace": ["motion/u_hungry"]}, "motion/u_hungry: 가져오지 않기와 대체를 함께 고를 수 없습니다"),
    ({"replace": "motion/u_hungry"}, "replace: 대체할 모션의 키 목록이어야 합니다")])
def test_a_wrong_choice_is_refused_and_writes_nothing(here, body, said):
    zip64 = mine_and_theirs(here)
    (user_motions.USER_MOTIONS_DIR / "u_nod.json").unlink()
    before = sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*"))
    with pytest.raises(ValueError, match=re.escape(said)):
        studio_server.work_import_apply({"zip": zip64, **body})
    assert sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*")) == before

def test_a_file_of_mine_that_cannot_be_read_cannot_be_replaced(here):
    record = motion_record()
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text("{not json")
    zip64 = work_zip({"user_motions/u_hungry.json": record})
    entry = next(e for e in studio_server.work_import_check({"zip": zip64})["entries"] if e["key"] == "motion/u_hungry")
    assert entry["state"] == "copy" and "replaceable" not in entry
    with pytest.raises(ValueError, match="대체할 수 있는 모션이 아닙니다"):
        studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
```

(기존 `here` 고정물의 `new_job` 대역은 `items`만 기록한다: 삭제 작업도 `here["jobs"]`에 들어간다.)

- [ ] **Step 2: 실행해 실패 확인** — `.venv/bin/python -m pytest tests/test_work_import.py -q` → 새 시험 실패, 기존 시험 통과.
- [ ] **Step 3: 구현** — 위 Interfaces대로. `here`를 읽을 수 없을 때(`{}`)는 `replaceable`을 넣지 않는다.
- [ ] **Step 4: 실행해 통과 확인** — 같은 명령 + `tests/test_work_export.py`, 모두 통과.
- [ ] **Step 5: 커밋** — `Work import: a motion is taken or left one by one, and one of the same name may replace mine, which goes to the trash`

### Task 3: 화면 — 내보내기 고르기 창과 가져오기의 모션 줄

**Files:**
- Modify: `catalog/viewer.html` (`#work-import` 옆에 `#work-export` 창, 스타일 479~483행 근처), `catalog/studio/work.js`, `tests/viewer_work.js`, `tests/test_work_import.py::test_the_work_menu_exports_lists_and_imports_in_the_page`, `docs/studio-app.md` 8절
- Test: `tests/test_work_import.py` (화면 시험)

**Interfaces:**
- Consumes: Task 1의 GET `/api/export/work`, POST 본문 `{"motions", "groups"}`; Task 2의 계획 항목 `replaceable`·`mine`, POST 본문 `skip`·`replace`, 답의 `replaced`·`deleteJob`.
- Produces (화면 시험이 읽는 것):
  - `#work-export` 창: `#work-export-body` 안에 모션마다 `input[data-motion="<이름>"]`(라벨 `<표시 이름> · <이름>`, 표시 이름이 없으면 이름만), 묶음마다 `input[data-group="catalog|types|sets"]`(있는 묶음만, 라벨 「아이템 모션 설정」·「스페셜 아이템 모션 타입」·「세트 N개」). `#work-export-all`(「모두」), `#work-export-none`(「모두 끄기」), `#work-export-ok`(하나도 없으면 disabled), `#work-export-cancel`. 처음엔 모두 체크.
  - 「작업 내보내기」를 누르면 GET 목록 → 창 열기. 「내보내기」가 모두 체크면 본문 `{}`(전부), 아니면 `{"motions", "groups"}`. 뒤는 지금과 같다(zip을 Finder에서 보이고 토스트).
  - 가져오기 창의 모션 묶음(`fieldset[data-group="motion"]`): `new` → `input[type=checkbox][data-motion-take="<키>"]`(체크, 라벨 「<이름>: 새로 추가」); `copy` → `select[data-motion-pick="<키>"]`(옵션 값 `copy`「사본으로 추가」(기본) · `replace`「내 것을 대체」(`replaceable`일 때만) · `skip`「가져오지 않음」, 라벨 「<이름>: 이름이 겹침」). `same`·`skip` 상태 표시는 지금과 같다.
  - 「가져오기」: 체크를 끈 new와 `skip`을 고른 copy → `skip`, `replace`를 고른 copy → `replace`. `replace`가 하나라도 있으면 먼저 `askYes("내 모션 대체", "내 모션 '<mine>'을(를) 가져온 것으로 바꿉니다. 내 것은 휴지통으로 옮겨 복구할 수 있습니다", {ok: "대체", cancel: "취소"})`(여럿이면 줄마다 한 문장); 취소면 아무것도 보내지 않는다.
  - 버튼 열림(`workImportReady`): 새 것 체크 · 사본/대체 선택 · 다른 설정 체크 중 하나라도 들어올 것이 있으면 열림.
  - 가져온 뒤 토스트에 대체한 수를 더한다(`… (대체 1개, 내 것은 휴지통)`). `deleteJob`이 있으면 기존 아이템 작업처럼 `pollJob`으로 따라간다.

- [ ] **Step 1: 화면 시험 고치기(실패)** — `test_the_work_menu_exports_lists_and_imports_in_the_page`의 zip에 `user_motions/u_hungry.json`(이 맥에도 다른 label로 있음)과 `user_motions/u_nod.json`(새 것)을 더한다(`motion_record` 사용, 이 맥의 `AVATAR_USER_MOTIONS_DIR`에 다른 label 파일을 써 둔다). `viewer_work.js`:
  - 내보내기: `#btn-export-work` → `#work-export` 열림 기다림 → 모션 줄·묶음 목록을 읽음 → `#work-export-none` 뒤 ok가 disabled인지 → 모션 하나만 체크해 내보냄 → 토스트 「작업을 내보냈습니다」.
  - 가져오기: `select[data-motion-pick="motion/u_hungry"]`를 `replace`로, `input[data-motion-take="motion/u_nod"]` 체크를 끔 → ok → 확인 창 `#ask-yes-ok` 누름.
  - 시험 단언: `exportDialog.motions`가 이 맥의 모션 이름 목록, `exportNoneOk == true`(disabled), 가져온 뒤 `api/user-motions`의 목록에 `u_hungry`의 label이 zip의 것이고 `u_nod`·`u_hungry_2`가 없음, 토스트에 「대체 1개」가 있음.
- [ ] **Step 2: 실행해 실패 확인** — `.venv/bin/python -m pytest tests/test_work_import.py -k page -q` → 창이 없어 실패.
- [ ] **Step 3: 구현** — 위 Produces대로 `viewer.html`·`work.js`. `docs/studio-app.md` 8절의 「확인 없이 zip 하나를 만들고」 문단과 「내 것은 지우지 않는다」 항목을 새 동작(고르는 창, 대체는 확인 후 휴지통)으로 고친다. 파일 머리 주석(`work.js` 1~13행)도 고친다.
- [ ] **Step 4: 실행해 통과 확인** — `.venv/bin/python -m pytest tests/test_work_import.py tests/test_work_export.py -q`, `node --check catalog/studio/work.js`.
- [ ] **Step 5: 전체 시험** — `.venv/bin/python -m pytest tests/ -q -x -p no:cacheprovider > <workspace>/full.log 2>&1` → 실패 0.
- [ ] **Step 6: 커밋** — `Work menu: the export asks what goes in, and the import lists each motion with copy, replace or leave`
