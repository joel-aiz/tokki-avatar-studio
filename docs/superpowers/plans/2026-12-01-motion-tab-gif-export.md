# 모션 탭 GIF 내보내기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모션 탭(움직임 → 아바타)의 「선택」 바에 「GIF로 내보내기」 단추를 더해, 고른 모션을 GIF로 저장한다.

**Architecture:** 서버의 `POST /api/motion-create/export-gif`(이미 있음, `folder`를 받음)를 그대로 쓴다. 화면의 `exportMotions`(`catalog/studio/jobs.js`)가 종류(`lottie`|`gif`)를 받아, 모션마다 `composeMotion`으로 만든 Lottie를 해당 엔드포인트로 보낸다. 서버·GIF 규격은 바꾸지 않는다.

**Tech Stack:** 바닐라 JS(`catalog/viewer.html`, `catalog/studio/jobs.js`), puppeteer 시험(`tests/viewer_export.js`), pytest(`tests/test_viewer.py`), Pillow(GIF 확인).

**Spec:** `docs/superpowers/specs/2026-12-01-motion-tab-gif-export-design.md`

## Global Constraints

- 커밋·푸시는 하지 않는다(사용자가 요청할 때만). 요청받으면 제목은 `Motion tab: the selection bar exports GIFs beside Lottie`처럼 바뀐 움직임을 영어 문장으로 쓴다.
- 서버 코드(`tools/studio_server.py`)와 GIF 규격(모션당 300프레임까지, 폭 400px, 흰 배경)은 바꾸지 않는다.
- Lottie 내보내기의 동작(오류가 나면 중단하고 토스트, 알림 문구 `Lottie n개를 저장했습니다`)은 한 글자도 바꾸지 않는다.
- 한 번에 하나의 내보내기만 돈다. `rigExporting` 하나를 두 종류가 함께 쓴다.
- 화면은 캡처해서 보지 않는다. 시험으로 확인하고, 눈으로 보는 확인은 사용자가 한다.
- 단추 글자는 `GIF로 내보내기`, 진행 중은 `GIF 만드는 중 i/n`, 알림은 `GIF n개를 저장했습니다`.

## Review Focus

- 고른 모션이 없거나 생성된 것이 없으면 GIF 단추는 비활성이다. → Task 1 시험(`opened.gif.disabled`).
- GIF를 만드는 동안 Lottie 단추도 막힌다(반대도 같다). → Task 1 시험(`during`).
- 첫 모션이 실패하면 다음 모션이 새 폴더를 만들고 그 뒤 모션이 그 폴더에 쓴다. → Task 2 시험(`fail="wave"`).
- 모두 실패하면 폴더도 「저장했습니다」 알림도 없고 건너뜀 토스트만 보인다. → Task 2 시험(`fail="wave,smile"`).
- 기존 Lottie 내보내기는 그대로 동작한다. → 기존 `test_picked_motions_are_exported_as_the_preview_plays_them`을 고치지 않고(기대값의 `gif` 칸만 더함) 통과시킨다.

---

### Task 1: GIF 단추와 내보내기

**Files:**
- Modify: `catalog/viewer.html:929, 940` (선택 단추 제목, 새 단추)
- Modify: `catalog/studio/jobs.js:47-62, 83-115` (`updatePickButtons`, `exportMotions`, 단추 `onclick`)
- Modify: `tests/viewer_export.js` (종류 선택, GIF 칸, 진행 중 상태)
- Test: `tests/test_viewer.py` (기존 `opened` 기대값에 `gif` 칸, 새 `test_picked_motions_are_exported_as_gifs`)

**Interfaces:**
- Produces: `exportMotions(names: string[], kind: "lottie" | "gif" = "lottie")`. GIF는 `api/motion-create/export-gif`로 `{ motion, lottie, folder? }`를 보낸다(첫 모션이 폴더를 만들고 나머지는 `saved[0].folderName`).
- Produces: 단추 `#btn-export-picked-gif`(글자 `GIF로 내보내기` 또는 `GIF로 내보내기 (n)`, n은 고른 것 중 생성된 모션 수).
- Produces: `tests/viewer_export.js`의 환경변수 `EXPORT_KIND`(`lottie` 기본 | `gif`)와 출력 칸 `during`(첫 내보내기 요청을 붙잡은 순간의 `bar()`), `toast`(`#toast` 글자).

- [ ] **Step 1: `tests/viewer_export.js`를 고친다**
  - `bar()`에 `gif: { text, disabled }`(`#btn-export-picked-gif`)를 더한다.
  - `EXPORT_KIND=gif`이면 `#btn-export-picked-gif`를 누른다. 이때 `page.setRequestInterception(true)`로 `.../export-gif` 요청을 가로채, 첫 요청을 붙잡은 순간의 `bar()`를 `during`에 담고 `continue()`한다(다른 요청은 모두 `continue()`).
  - 누른 뒤 `#notes .note-bar`를 기다리지 않고 `page.waitForFunction(() => rigExporting === false)`로 끝을 기다린다. 알림이 있으면 기존대로 `note`·`revealed`를 만들고, 없으면 `note: null`이다.
  - 출력에 `toast: await page.$eval('#toast', (e) => e.textContent)`를 더한다.

- [ ] **Step 2: `tests/test_viewer.py`에 시험을 쓴다**
  - 기존 시험의 `shown["opened"]` 기대값에 `"gif": {"text": "GIF로 내보내기", "disabled": True}`를 더한다.
  - 헬퍼 `_gif_export(store, out_dir, fail="")`: `out_dir.mkdir(parents=True, exist_ok=True)` 뒤 `run_server(store, {"AVATAR_OUTPUT_DIR": str(out_dir / "output"), "AVATAR_REVEAL_LOG": str(out_dir / "reveal.jsonl")})`로 서버를 띄우고 `node tests/viewer_export.js <url> <SELECTIONS["face2"]> wave smile`를 `EXPORT_KIND=gif`(`fail`이 있으면 `EXPORT_FAIL=<fail>`도, Task 2에서 쓴다)로 돌려 `json.loads(stdout)`를 돌려준다.
  - 새 시험:

```python
def test_picked_motions_are_exported_as_gifs(store, tmp_path):  # noqa: F811
    """GIF로 내보내기: the motions picked under 선택 are written together to a new output/<YYYY-MM-DD_NN>/<motion>.gif."""
    folder = f"{datetime.date.today().isoformat()}_01"
    shown = _gif_export(store, tmp_path)
    assert shown["opened"]["gif"] == {"text": "GIF로 내보내기", "disabled": True}
    assert shown["picked"]["gif"] == {"text": "GIF로 내보내기 (2)", "disabled": False}
    # while the first GIF is being made: it says so, and the Lottie button is shut too
    assert shown["during"]["gif"] == {"text": "GIF 만드는 중 1/2", "disabled": True}
    assert shown["during"]["disabled"] is True
    assert shown["note"] == {"text": f"GIF 2개를 저장했습니다output/{folder}클릭하면 Finder에서 엽니다✕", "bars": 1}, shown["note"]
    assert sorted(p.name for p in (tmp_path / "output").iterdir()) == [folder]
    assert sorted(p.name for p in (tmp_path / "output" / folder).iterdir()) == ["smile.gif", "wave.gif"]  # (no .json)
    for name in ("wave", "smile"):
        lottie = shown["composed"][name]
        with Image.open(tmp_path / "output" / folder / f"{name}.gif") as gif:
            # (Pillow joins neighbouring frames that are the same, so n_frames can be under the Lottie's frames)
            assert gif.format == "GIF" and gif.width <= 400 and gif.info["loop"] == 0
            assert 2 <= gif.n_frames <= round(lottie["op"] - lottie.get("ip", 0))
    assert shown["closed"]["open"] is False and shown["closed"]["label"] == "선택"
```

  (`from PIL import Image`가 없으면 파일 위쪽 import에 더한다.)

- [ ] **Step 3: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -k picked_motions -v`
Expected: 두 시험 모두 FAIL(`#btn-export-picked-gif`가 없어 `viewer_export.js`가 null의 `textContent`를 읽다 죽음).

- [ ] **Step 4: 단추를 더한다 (`catalog/viewer.html`)**
  - `#btn-export-picked` 바로 뒤에 `<button type="button" class="primary" id="btn-export-picked-gif" title="...">GIF로 내보내기</button>`. 제목: `선택한 모션을 미리보기에서 재생되는 그대로 output/&lt;날짜_번호&gt;/&lt;모션&gt;.gif 에 저장합니다. 공유해서 확인하는 용도이고 다시 가져올 수는 없습니다. 생성되지 않은 모션은 뺍니다`.
  - `#btn-pick-motions`의 제목을 `모션을 여러 개 골라 한 번에 생성 · Lottie 내보내기 · GIF로 내보내기 · 초기화합니다`로 바꾼다.

- [ ] **Step 5: `catalog/studio/jobs.js`를 고친다**
  - `updatePickButtons`: `exportable`로 GIF 단추의 글자(`GIF로 내보내기` / `GIF로 내보내기 (n)`, `rigExporting`이 아닐 때만)와 `disabled`(`!exportable || rigExporting`)를 정한다. Lottie 단추 줄은 그대로 둔다.
  - `exportMotions(names, kind = "lottie")`: 엔드포인트(`kind === "gif" ? "api/motion-create/export-gif" : "api/export/lottie"`), 진행 문구(Lottie는 지금 문구 그대로, GIF는 `GIF 만드는 중 ${i}/${n}`을 `#btn-export-picked-gif`에), 알림의 `Lottie`/`GIF` 낱말만 종류에 따라 바꾼다. 요청 본문에는 `draftId` 같은 Lottie 전용 칸을 넣지 않는다(지금도 안 넣는다).
  - `#btn-export-picked-gif`의 `onclick = () => exportMotions([...rigChecked], "gif")`.

- [ ] **Step 6: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -k picked_motions -v`
Expected: 두 시험 PASS.

---

### Task 2: 만들 수 없는 모션은 건너뛰고, 문서를 맞춘다

**Files:**
- Modify: `catalog/studio/jobs.js` (`exportMotions`의 GIF 경로)
- Modify: `tests/viewer_export.js` (`EXPORT_FAIL`)
- Test: `tests/test_viewer.py`
- Modify: `docs/motion-creator.md:209, 248-250`

**Interfaces:**
- Consumes: Task 1의 `exportMotions(names, kind)`, `_gif_export(store, out_dir, fail="")`.
- Produces: `tests/viewer_export.js`의 환경변수 `EXPORT_FAIL`(쉼표로 나눈 모션 이름): 그 모션의 `export-gif` 요청에 `400 {"error": "lottie: GIF는 1~300프레임까지 만들 수 있습니다 (이 모션은 301프레임)"}`로 답한다.

- [ ] **Step 1: `tests/viewer_export.js`에 `EXPORT_FAIL`을 더한다.** Task 1의 요청 가로채기에서, 본문 `motion`이 목록에 있으면 `req.respond({ status: 400, contentType: 'application/json', body: <위 JSON> })`.

- [ ] **Step 2: 시험을 쓴다 (`tests/test_viewer.py`)**

```python
def test_a_motion_that_cannot_be_a_gif_is_left_out_of_the_gif_export(store, tmp_path):  # noqa: F811
    """The server refuses one motion (400): that one is left out, the rest go on, and the notice says how many were left out."""
    folder = f"{datetime.date.today().isoformat()}_01"
    one = _gif_export(store, tmp_path / "one", fail="wave")  # (the first fails: the second makes the folder)
    assert one["note"]["text"] == f"GIF 1개를 저장했습니다output/{folder}클릭하면 Finder에서 엽니다✕", one["note"]
    assert [p.name for p in (tmp_path / "one" / "output" / folder).iterdir()] == ["smile.gif"]
    assert one["toast"].startswith("GIF로 만들지 못해 건너뛴 모션 1개: ") and "301프레임" in one["toast"], one["toast"]
    every = _gif_export(store, tmp_path / "all", fail="wave,smile")
    assert every["note"] is None and list((tmp_path / "all" / "output").glob("*")) == []  # (no folder, no notice)
    assert every["toast"].startswith("GIF로 만들지 못해 건너뛴 모션 2개: "), every["toast"]
```

- [ ] **Step 3: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -k left_out_of_the_gif -v`
Expected: FAIL(지금은 첫 실패에서 중단해 `smile.gif`가 없다).

- [ ] **Step 4: `exportMotions`의 GIF 경로를 고친다 (`jobs.js`)**
  - `kind === "gif"`일 때만, 모션 하나의 요청이 `e.status === 400`으로 실패하면 `skipped.push({ name, message: e.message })` 하고 다음 모션으로 간다. 그 밖의 오류(네트워크, 500 등)와 Lottie는 지금처럼 중단하고 토스트한다.
  - 끝에서 `skipped`가 있으면 `toast(`GIF로 만들지 못해 건너뛴 모션 ${skipped.length}개: ${motionLabel(skipped[0].name)} — ${skipped[0].message}`)`을 알림(`noteSaved`)보다 먼저 부른다. 저장된 것이 있으면 알림, 하나도 없으면 알림도 `내보낼 수 있는 모션이 없습니다` 토스트도 내지 않는다.
  - 알림의 「생성되지 않은 k개는 뺐습니다」 k는 건너뛴 것을 빼고 센다(`names.length - saved.length - skipped.length`).

- [ ] **Step 5: 문서를 맞춘다 (`docs/motion-creator.md`)**
  - 209줄의 내보내기 안내바 설명에 모션 탭의 「GIF로 내보내기」를 더한다.
  - 248-250줄 「선택」 바의 단추 목록에 「GIF로 내보내기」를 더하고, 한 문장으로 쓴다: 고른 모션을 새 폴더 하나에 `<모션>.gif`로 저장, 모션당 300프레임까지라 넘는 모션은 건너뛰고 토스트로 알림, 다시 가져올 수 없음.

- [ ] **Step 6: 관련 시험을 모두 돌린다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py tests/test_motion_create_page.py tests/test_app_mode.py -q`
Expected: 모두 PASS. 실패하면 시험이나 기대값을 고치지 말고 원인을 먼저 본다.
