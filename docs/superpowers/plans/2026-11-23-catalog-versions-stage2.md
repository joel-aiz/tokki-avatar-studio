# 카탈로그 버전 2단계 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 새 카탈로그 버전을 불러올 때 그림이 같은 아이템의 모션 조각을 이전 버전에서 가져오고, 이전 버전과의 차이를 보이고, 「신규」 · 「다시 맞춰야 함」 · 다른 버전의 이력 · 세트의 없는 아이템을 표시한다.

**Architecture:** 새 모듈 `pipeline/catalog_art.py`가 버전 폴더 하나의 「그림 해시」(모든 아이템에 공통인 장면 해시 `context` + 아이템마다 해시)를 계산하고, 두 버전을 비교하고, 같은 아이템의 조각을 복사한다. `catalog_store.load_master`가 `.incoming-*` 안에서 이것을 불러 `art.json`과 `meta.json`의 `diff`를 쓴다. 서버는 `/api/manifest`에 지금 버전의 차이와 「다시 맞춰야 함」을 실어 보내고, 화면(`catalogs.js`, `items.js`, `itemedit.js`, `avatar.js`)이 표시한다.

**Tech Stack:** Python 3 (pipeline, `tools/studio_server.py`), 바닐라 JS(스튜디오), pytest, puppeteer-core 화면 시험(`tests/viewer_*.js`, `tests/test_viewer.py`가 돌림).

**Spec:** `docs/superpowers/specs/2026-11-19-catalog-versions-design.md` 6절 「2단계」, 1단계 문서 `docs/catalog-versions.md` 9절.

## Global Constraints

- 사용자 결정(2026-11-23): 차이는 **에셋을 받은 뒤, 전환 전에** 보인다. 받기 전 확인 창은 지금 그대로 둔다.
- 불러오기는 다른 버전 폴더의 파일을 하나도 바꾸지 않는다. 쓰기는 `.incoming-*` 안에서만, 넣기는 한 번의 rename(1단계 규칙 그대로).
- 그림 해시는 파일 **내용**으로 계산한다. 에셋 경로(파일 이름)가 달라도 내용이 같으면 같은 그림이다. 가격 · 획득 방법(`monetization`) 같은 그림과 상관없는 필드는 넣지 않는다.
- 장면 해시(`context`)가 다르면(기본 몸 · 얼굴, 기준 조합 아이템, `layerBands` · `layerVisibilityDefaults` · `colorBindings`가 바뀜) 조각을 하나도 복사하지 않는다. 아이템의 조각은 「기본 몸 + 견본 얼굴 + 아이템」 장면에서 만들어지고 만화 기호 위치는 기준 조합(`catalog_scene.REFERENCE_SELECTION`)의 머리 상자에서 정해지기 때문이다.
- 카탈로그 경로는 `catalog_store`에서 읽는다. `ROOT / "catalog" / ...`를 새로 쓰지 않는다.
- 화면에 넣는 글(버전 이름, 아이템 id)은 `esc` 또는 `textContent`로만.
- 문구(그대로 쓴다):
  - 전환 확인: `「{name}」을 불러왔습니다.\n{from}과 비교: 아이템 추가 {a}개 · 삭제 {r}개 · 그림 바뀜 {c}개\n모션 조각을 그대로 가져온 아이템 {n}개, 나머지는 스튜디오에서 다시 생성합니다.\n이 버전으로 바꿀까요?`
  - 장면이 바뀐 경우 셋째 줄: `기본 몸·얼굴 그림이 바뀌어 모션 조각을 모두 다시 생성해야 합니다.`
  - 이전 버전이 없을 때: `「{name}」을 불러왔습니다. 이 버전으로 바꿀까요?`
  - 전환을 취소했을 때 상태 줄: `불러왔습니다. 「카탈로그 ▾」에서 바꿀 수 있습니다`
  - 배지: `신규`, `다시 맞춰야 함`. 거르기 단추: `신규`.
  - 「다시 맞춰야 함」 이유: 설정 오류가 있으면 `설정이 그림과 맞지 않습니다`, 없으면 `그림이 바뀌었습니다. 움직임을 확인해 주세요`.
  - 다른 버전의 이력: 목록 줄 끝 ` · {ver}에서 만든 버전`, 열 때 토스트 `{ver}에서 만든 버전입니다. 지금 카탈로그의 그림과 다를 수 있습니다`.
  - 세트 카드: `없는 아이템 {n}개`.
- 커밋은 기능 하나에 하나, 제목은 바뀐 동작을 영어 문장으로(저장소 관례), 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 시험: `.venv/bin/python -m pytest tests/` 전체가 통과해야 끝난다.

## Review Focus

1. 이전 버전이 예전 구조에서 옮긴 0.52.5(`legacy: true`, `art.json` 없음, `master.json` 없음)일 때 → `art.json`이 없으면 계산해서 비교하고, 그 폴더에는 아무것도 쓰지 않는다. (Task 2 시험 `test_a_version_without_art_is_compared_without_writing_to_it`)
2. 조각 저장소의 매니페스트에 `error`가 있는 항목, 또는 폴더가 없는 항목 → 복사하지 않는다. (Task 1 `test_carry_skips_errors_and_missing_folders`)
3. 얼굴 색상(같은 그룹의 같은 그림)은 원본 아이템 키로 저장된다(`catalog_rig.shared_rigs`) → 매니페스트 키 단위로 비교하므로 원본의 그림이 같으면 그대로 복사된다. 새 버전에서 원본이 사라졌으면 복사되지 않는다. (Task 1 `test_carry_works_per_manifest_key`)
4. 「다시 맞춰야 함」을 저장으로 확인한 뒤 → 그 버전에서 다시 뜨지 않는다. 다른 버전에는 영향이 없다(`reviewed.json`은 버전 폴더 안). (Task 3 `test_a_save_clears_realign`)
5. 같은 마스터를 다시 불러와 「이미 불러온 버전」이 될 때 → 차이 확인 없이 지금처럼 「그 버전으로 바꿀까요?」만 묻는다. (Task 4 화면 시험의 dialogs 비교)

---

### Task 1: 그림 해시 · 차이 · 조각 복사 (`pipeline/catalog_art.py`)

**Files:**
- Create: `pipeline/catalog_art.py`
- Test: `tests/test_catalog_art.py`

**Interfaces:**
- Produces:
  - `ART_FILE = "art.json"`
  - `art_of(folder: Path) -> dict` → `{"context": str, "items": {"slot/id": str}}` (16자 hex sha256)
  - `cached_art(folder: Path) -> dict` → `folder/ART_FILE`이 올바른 모양이면 그것, 아니면 `art_of(folder)`. 파일을 쓰지 않는다.
  - `diff(old: dict, new: dict) -> dict` → `{"added": [...], "removed": [...], "changed": [...]}` 키 정렬
  - `carry_rigged(old_folder: Path, new_folder: Path, old: dict, new: dict) -> list[str]` → 복사한 매니페스트 키(정렬)

해시 규칙:
- 레이어 하나 = `{"layerKey", "visibleWhen"(없으면 null), "assets": {키: 파일 내용 sha256 (파일 없으면 "missing")}}`. 에셋 값은 `folder / 값` 경로다.
- 아이템 해시 = `{"layers": [레이어…], "tags", "group"}`의 `json.dumps(sort_keys=True)` sha256.
- `context` = `{"base": base 레이어들(같은 변환), "layerBands", "layerVisibilityDefaults", "colorBindings", "reference": {슬롯: 그 슬롯의 REFERENCE_SELECTION 아이템 해시(아이템이 없으면 null)}}`의 sha256. `REFERENCE_SELECTION`은 `catalog_scene`에서 import한다(견본 얼굴 `faceexpression001-01`도 여기 들어 있다). 팔레트 아이템은 레이어가 없으므로 `palette`까지 넣는다: 아이템 해시 입력에 `"palette": item.get("palette")`를 더한다.
- `catalog.json`을 그대로 읽는다(`fixes.json`은 두 버전에 같게 적용되므로 넣지 않는다).

복사 규칙(`carry_rigged`):
- `old["context"] != new["context"]` 또는 `old_folder/rigged/manifest.json`이 없으면 `[]`.
- 매니페스트의 `items` 키 K마다: `error`가 없고, `old["items"].get(K) == new["items"].get(K)`(둘 다 있음), `old_folder/rigged/K/`가 폴더이면 `new_folder/rigged/K/`로 `copytree`.
- `old_folder/rigged/_tracks/`가 있으면 복사.
- `new_folder/rigged/manifest.json` = 예전 매니페스트에서 `items`만 복사한 키로 줄인 것(나머지 필드 그대로). 복사한 키가 없으면 매니페스트도 `_tracks`도 쓰지 않는다.

- [ ] **Step 1: 실패하는 시험 작성** — `tests/test_catalog_art.py`. 모듈 범위 fixture가 `tests/fixtures/catalog`를 tmp로 한 번 복사하고(`old`), 시험마다 `old`를 다시 복사한 `new`를 고친다. 바꿀 아이템은 기준 조합 밖의 아이템(`bditem` 슬롯의 첫 아이템, 시험 안에서 찾는다).

```python
def test_the_same_folder_has_the_same_art(old): assert catalog_art.art_of(old) == catalog_art.art_of(copy_of(old))
def test_an_items_drawing_changed_changes_only_its_hash(old, new):  # 그 아이템 svg 끝에 "<!-- x -->" 추가
    a, b = art_of(old), art_of(new); assert a["context"] == b["context"]
    assert [k for k in a["items"] if a["items"][k] != b["items"][k]] == [key]
def test_a_renamed_asset_with_the_same_bytes_keeps_the_hash(old, new)  # 파일 이름과 catalog.json 경로를 함께 바꿈
def test_a_price_change_keeps_the_hash(old, new)  # monetization만 바꿈
def test_the_base_or_a_reference_item_changes_the_context(old, new)  # base 첫 svg 또는 hair028 svg 바꿈 → context 다름
def test_diff_lists_added_removed_changed():
    assert diff({"items": {"a/1": "x", "a/2": "y"}}, {"items": {"a/2": "z", "a/3": "w"}}) == \
        {"added": ["a/3"], "removed": ["a/1"], "changed": ["a/2"]}
def test_cached_art_reads_the_file_and_never_writes(old)  # art.json 없을 때 계산, 폴더 digest 그대로; 있으면 그 값
def test_carry_copies_the_same_items_only(old, new)
    # old/rigged: manifest {"format": 51, "motions": {...}, "items": {K_same: {...}, K_changed: {...}}}, 각 폴더에 static.json, _tracks/idle.json
    # → 반환 [K_same], new/rigged/K_same/static.json 있음, K_changed 폴더 없음, new manifest items == {K_same}, 다른 필드 같음,
    #   _tracks/idle.json 있음, old 폴더 digest 그대로
def test_carry_copies_nothing_when_the_context_changed(old, new)  # 반환 [], new/rigged 없음
def test_carry_skips_errors_and_missing_folders(old, new)
def test_carry_works_per_manifest_key(old, new)  # 매니페스트 키가 원본(faceexpression001-01)인 얼굴: 그림 같으면 복사
```

- [ ] **Step 2: 실패 확인** — Run: `.venv/bin/python -m pytest tests/test_catalog_art.py -q` / Expected: `ModuleNotFoundError: catalog_art`
- [ ] **Step 3: `pipeline/catalog_art.py` 구현** (위 인터페이스와 규칙대로. 해시 함수는 `catalog_store.source_sha`처럼 `hashlib.sha256(...).hexdigest()[:16]`)
- [ ] **Step 4: 통과 확인** — 같은 명령 / Expected: 모두 PASS
- [ ] **Step 5: 커밋** — `Catalog art: each item's drawing and the scene every item is rigged in hashed, two versions compared, the same items' fragments carried`

### Task 2: 불러오기가 차이를 적고 조각을 가져온다 (`catalog_store.load_master`)

**Files:**
- Modify: `pipeline/catalog_store.py` (`load_master`, 상단 상수, docstring)
- Modify: `tools/studio_server.py` (`run_catalog`의 반환)
- Test: `tests/test_catalog_store.py`, `tests/test_catalog_server.py`

**Interfaces:**
- Consumes: Task 1의 `art_of`, `cached_art`, `diff`, `carry_rigged`, `ART_FILE`
- Produces:
  - 새 버전 폴더의 `art.json`(언제나)
  - `meta.json`의 `"diff"`: 이전 버전(`from`)이 있을 때만 `{"from": 이름, "added": [...], "removed": [...], "changed": [...], "carried": [...], "sameBase": bool}`, 없으면 키 없음
  - `run_catalog` → `{"name", "diff": {"from", "added": n, "removed": n, "changed": n, "carried": n, "sameBase"} | None}` (개수만)

- [ ] **Step 1: 실패하는 시험 작성** (`tests/test_catalog_store.py`, 기존 `loading`, `fake_fetch`, `master_of_fixture`, `digest` 사용)

```python
def test_a_load_writes_its_art(loading)  # 첫 불러오기: art.json 있음, art == art_of(folder), meta에 "diff" 없음
def test_a_load_after_another_says_the_diff_and_carries_the_same_items(loading):
    # 첫 버전을 불러와 current로 두고 그 rigged/에 매니페스트(두 아이템: 같은 것, 그림 바뀔 것)와 조각을 만든다.
    # 두 번째 마스터: version "0.53.0", 한 아이템 삭제, 한 아이템 복제해 새 id, 한 아이템은 fetch가 다른 내용을 씀
    meta = ...; d = meta["diff"]
    assert d["from"] == "0.52.5" and d["sameBase"] is True
    assert d["added"] == [new_key] and d["removed"] == [gone_key] and d["changed"] == [changed_key]
    assert d["carried"] == [same_key]
    assert (folder / "rigged" / same_key / "static.json").is_file() and not (folder / "rigged" / changed_key).exists()
    assert digest(first) == before  # 이전 버전 폴더는 바뀌지 않음
def test_a_version_without_art_is_compared_without_writing_to_it(loading)  # 첫 버전의 art.json을 지운 뒤 불러옴
```

`tests/test_catalog_server.py`: `test_catalogs_are_listed_and_loaded`의 작업 결과에 `"diff"` 키가 있고 첫 불러오기는 `None`인지 더한다.

- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_catalog_store.py tests/test_catalog_server.py -q` / Expected: 새 시험 FAIL
- [ ] **Step 3: 구현** — `load_master`에서 `check_whole` 다음, 설정 복사 뒤에: `import catalog_art`(함수 안, `build_catalog_viewer`처럼), `new = art_of(incoming)`을 `incoming/ART_FILE`에 쓴다. `in_use`가 버전 폴더면 `old = cached_art(in_use)`, `carried = carry_rigged(in_use, incoming, old, new)`, `meta["diff"] = {"from": in_use.name, **diff(old, new), "carried": carried, "sameBase": old["context"] == new["context"]}`. `run_catalog`는 `meta.json`을 읽어 개수만 돌려준다.
- [ ] **Step 4: 통과 확인** — 같은 명령 / Expected: PASS
- [ ] **Step 5: 커밋** — `Catalog load: a new version starts with the fragments of the items drawn as before and says what changed since the version in use`

### Task 3: 서버가 지금 버전의 차이와 「다시 맞춰야 함」을 알린다

**Files:**
- Modify: `pipeline/catalog_store.py` (`REVIEWED = "reviewed.json"`, `reviewed() -> set[str]`, `mark_reviewed(key: str) -> None`)
- Modify: `tools/studio_server.py` (`/api/manifest` 응답, `item_motion_save` · `hair_motion_save`, 상단 API 설명)
- Test: `tests/test_catalog_store.py`, `tests/test_item_motion_server.py`

**Interfaces:**
- Consumes: Task 2의 `meta.json` `"diff"`
- Produces: `/api/manifest`의 `"catalog"`: `{"name": active_name() 또는 None, "from": 이전 버전 또는 None, "added": ["slot/id"...], "changed": [...], "realign": {"slot/id": 이유 문구}}`
  - `realign` = `changed` 가운데 설정이 있는 아이템(`accessories.load()`에 있거나, 헤어면 `hair_motion.load()`에 있음)에서 `reviewed()`를 뺀 것. 이유는 `accessories.errors({item: parts}, Catalog())`가 비어 있지 않으면 `설정이 그림과 맞지 않습니다`, 아니면 `그림이 바뀌었습니다. 움직임을 확인해 주세요`(헤어는 늘 뒤의 문구). 오류 검사는 이 목록의 아이템에만 한다.
  - `reviewed()`/`mark_reviewed()`는 지금 버전이 버전 폴더일 때만 읽고 쓴다(아니면 빈 집합 / 아무것도 안 함). 파일은 `{"items": [...]}`, tmp 파일에 쓰고 `os.replace`.

- [ ] **Step 1: 실패하는 시험 작성**

```python
# test_catalog_store.py
def test_reviewed_items_are_kept_in_the_version_folder(catalogs)  # mark_reviewed 두 번 → reviewed() == {..}, 다른 버전 폴더엔 파일 없음
def test_reviewed_is_empty_without_a_version_folder(tmp_path, monkeypatch)  # AVATAR_CATALOG_DIR=고정본: 빈 집합, mark는 아무 파일도 안 만듦
# test_item_motion_server.py (기존 서버 fixture에 버전 폴더를 쓰는 방식이 없으면 그 파일의 패턴대로 meta.json에 diff를 넣은 버전 폴더를 만든다)
def test_the_manifest_says_the_catalogs_diff_and_what_to_realign(...)
def test_a_save_clears_realign(...)  # POST api/item-motion/save 뒤 /api/manifest의 realign에서 빠짐
```

- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_catalog_store.py tests/test_item_motion_server.py -q`
- [ ] **Step 3: 구현** — 함수 `catalog_diff_info()`를 서버에 두고 `/api/manifest`에서 `manifest["catalog"] = catalog_diff_info()`. 저장 두 곳(설정을 쓴 뒤)에서 `catalog_store.mark_reviewed(f"{slot}/{item}")`. 서버 머리 API 설명에 `"catalog"`를 적는다.
- [ ] **Step 4: 통과 확인** — 같은 명령 / Expected: PASS
- [ ] **Step 5: 커밋** — `Studio server: the manifest says what the version in use added and redrew, and an item whose settings may not fit its new drawing till it is saved`

### Task 4: 불러온 뒤 차이를 보이고 바꿀지 묻는다 (`catalogs.js`)

**Files:**
- Modify: `catalog/studio/catalogs.js` (`loadCatalogFile`, 머리 주석)
- Test: `tests/viewer_catalogs.js`, `tests/test_viewer.py`(그 시험의 dialogs 기대값)

**Interfaces:**
- Consumes: Task 2의 작업 결과 `job.result.diff`
- Produces: 없음

- [ ] **Step 1: 실패하는 시험 작성** — `tests/test_viewer.py`에서 `viewer_catalogs.js`를 돌리는 시험의 기대 dialogs에 두 번째 마스터를 불러온 뒤의 문구(Global Constraints의 전환 확인, 숫자는 그 시험의 두 마스터 차이: 빠진 아이템 1개가 「삭제」로 셈)를 넣는다. 첫 불러오기는 `「…」을 불러왔습니다. 이 버전으로 바꿀까요?`.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_viewer.py -q -k catalog` / Expected: dialogs 불일치로 FAIL
- [ ] **Step 3: 구현** — 작업이 `done`이면 `catalogLoadedText(name, diff)`로 문구를 만들어 `confirm`, 확인하면 `switchCatalog(name)`, 취소하면 `catalogSay("불러왔습니다. 「카탈로그 ▾」에서 바꿀 수 있습니다")`. `answer.same` 흐름은 그대로.
- [ ] **Step 4: 통과 확인** — 같은 명령 / Expected: PASS
- [ ] **Step 5: 커밋** — `Catalog menu: a version loaded says what changed since the one in use and asks before switching to it`

### Task 5: 아이템 목록의 「신규」 · 「다시 맞춰야 함」 (`items.js`)

**Files:**
- Modify: `catalog/studio/items.js` (`renderItemsList`, `renderItemsActions`, 머리 주석), 배지 색이 필요하면 스튜디오 css(`badge motion`이 정의된 곳)
- Test: `tests/viewer_items.js`, `tests/test_viewer.py`

**Interfaces:**
- Consumes: Task 3의 `manifest.catalog` (`added`, `realign`; 없으면 둘 다 빈 것으로)
- Produces: 없음

- [ ] **Step 1: 실패하는 시험 작성** — `viewer_items.js`에서 페이지의 `manifest.catalog = {name: "0.53.0", from: "0.52.5", added: ["bditem/<첫 아이템>"], changed: [...], realign: {"bditem/backitem004": "그림이 바뀌었습니다. 움직임을 확인해 주세요"}}`로 바꾸고 `renderItemsList()` 뒤: 첫 아이템 칸에 `신규` 배지, backitem004 칸에 `다시 맞춰야 함` 배지, 거르기 `신규`를 누르면 칸이 하나, backitem004를 고르면 하단 바 상태 글이 `다시 맞춰야 함 · 그림이 바뀌었습니다. 움직임을 확인해 주세요 · `로 시작함을 출력하고 `test_viewer.py`가 확인한다.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_viewer.py -q -k items`
- [ ] **Step 3: 구현** — 거르기 목록에 `["new", "신규"]`(added가 비어 있으면 단추를 숨김), 칸에 `<span class="badge new">신규</span>`, `<span class="badge realign">다시 맞춰야 함</span>`(title에 이유), 하단 바 상태 앞에 `다시 맞춰야 함 · {이유} · `. 헤어 탭도 같은 칸 함수를 쓴다.
- [ ] **Step 4: 통과 확인** — 같은 명령
- [ ] **Step 5: 커밋** — `Item tabs: an item new in this catalog version is badged 신규 and filtered by it, and one redrawn with settings is badged 다시 맞춰야 함`

### Task 6: 다른 버전에서 만든 아이템 이력 표시

**Files:**
- Modify: `tools/studio_server.py` (`keep_item_draft`가 `"catalogVersion": catalog_store.active_name()` 기록, `listed_item_draft`가 그 값을 넘김(문자열 아니면 None))
- Modify: `catalog/studio/itemedit.js` (`openItemWork`가 `catalogVersion`을 담음, `renderItemVersions`의 줄 끝 표시, `showItemVersion`의 토스트), `addItemVersion`은 지금 버전 이름을 담음
- Test: `tests/test_item_motion_server.py`

**Interfaces:**
- Consumes: Task 3의 `manifest.catalog.name`
- Produces: 이력 기록의 `catalogVersion`

- [ ] **Step 1: 실패하는 시험 작성** — `test_an_item_version_keeps_the_catalog_version_it_was_made_in`: 저장 뒤 `GET /api/item-drafts`의 항목과 `GET /api/item-drafts/<id>`에 `catalogVersion`(시험 서버는 고정본이라 `active_name()` 값 그대로, 예: `"catalog"`)이 있다. 예전 기록(키 없음)은 `None`.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_item_motion_server.py -q -k catalog_version`
- [ ] **Step 3: 구현** — 서버 두 함수, 화면은 `x.catalogVersion && manifest?.catalog?.name && x.catalogVersion !== manifest.catalog.name`일 때만 표시(`esc`).
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `Item editor: a version made in another catalog version says so in 이력 and as it opens`

### Task 7: 세트 카드의 「없는 아이템」 (`avatar.js`)

**Files:**
- Modify: `catalog/studio/avatar.js` (`renderSaved`)
- Test: `tests/viewer_sets.js`, `tests/test_sets_viewer.py`

**Interfaces:**
- Consumes: 기존 `sanitizeSelection(raw) -> {sel, dropped}`
- Produces: 없음

- [ ] **Step 1: 실패하는 시험 작성** — `test_sets_viewer.py`에 카탈로그에 없는 아이템 두 개(`"top": "top999"`, `"nosuchslot": "x"`)를 가진 세트를 넣고, 카드의 `.missing` 글이 `없는 아이템 2개`인지, 정상 세트 카드에는 `.missing`이 없는지 본다(`viewer_sets.js`가 카드마다 그 글을 출력하게 고친다).
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_sets_viewer.py -q`
- [ ] **Step 3: 구현** — 카드의 `sub` 뒤에 `dropped.length`가 있으면 `<div class="sub missing">없는 아이템 {n}개</div>`(title: 빠진 항목 목록, `esc`).
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `Sets: a set wearing items this catalog version lacks says how many on its card`

### Task 8: 문서와 전체 시험

**Files:**
- Modify: `docs/catalog-versions.md` (1절 폴더 구조에 `art.json` · `reviewed.json`, 2절 「새 버전은 … 복사하지 않는다」를 그림 해시 복사로, 5절 불러오기 순서, 9절을 「2단계」 설명으로 바꾸고 남은 것만 남김)
- Modify: `docs/superpowers/specs/2026-11-19-catalog-versions-design.md` (6절 2단계에 「차이는 받은 뒤 전환 전에 보인다(2026-11-23 사용자 결정)」 한 줄)
- Modify: `CLAUDE.md` 공통 「카탈로그」 항목에 「새 버전은 그림이 같은 아이템의 모션 조각을 가져온다(`pipeline/catalog_art.py`)」 한 구절

- [ ] **Step 1: 문서 고치기**
- [ ] **Step 2: 전체 시험** — Run: `.venv/bin/python -m pytest tests/ -q` / Expected: 모두 PASS(실패하면 원인을 먼저 보고한다)
- [ ] **Step 3: 커밋** — `Docs: a new catalog version carries the fragments of items drawn as before and marks what is new or redrawn`
