# 모션 만들기 지시서 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 만들기 전에 AI가 채운 지시서(고칠 부위·길이·새 그림의 자리·크기·움직임·타이밍)를 디자이너가 고치고, 서버가 결과를 그 지시서에 맞추며, 범위 밖에서 바뀐 부위를 보이고 하나씩 되돌리게 한다.

**Architecture:** 부위 판정(`pipeline/motion_parts.py`)과 지시서(`pipeline/motion_brief.py`)를 새 모듈로 두고, `motion_ai`에 지시서 호출과 지시서를 담은 만들기를 더한다. 서버는 지시서 작업(`/api/motion-brief`)·지시서를 맞춘 만들기·되돌리기(`/api/motion-create/revert`)를 더하고, 화면(`create.js`)에 고칠 범위 칩·지시서 카드·범위 밖 변경 목록을 둔다. 코멘트(설계의 흐름 B)는 다음 계획이다.

**Tech Stack:** Python 3 (numpy), 표준 라이브러리 HTTP 서버(`tools/studio_server.py`), 바닐라 JS(`catalog/studio/*.js`), pytest, node(화면 논리 시험).

**Spec:** `docs/superpowers/specs/2026-11-11-motion-brief-and-comments-design.md` (1·2단계 규칙: `docs/motion-creator.md`)

## Global Constraints

- 시험: `.venv/bin/python -m pytest tests/` (main 폴더에서, `.venv`는 저장소 안에 있음). 전체 약 15분.
- 작업은 main 브랜치에서 바로 커밋한다(사용자가 정함). 푸시하지 않는다.
- 사용자에게 보이는 글(오류·고친 곳·경고·화면)은 한국어, 코드·식별자는 영어. 커밋 제목은 바뀐 동작을 영어 문장으로.
- AI의 답은 이미 돈이 들었다: 맞출 수 있는 것은 맞추고 「고친 곳」에 적는다. 거절은 모르는 이름과 형식이 틀린 값에만.
- 요청 글·이미지·지시서·편집 층은 작업 표시·로그·타이밍 기록에 넣지 않는다(지금 `create_inputs`로 넘기는 방식).
- 그림 없는 모션의 `motion_hash`·JSON·구운 결과는 바이트까지 그대로여야 한다(기존 시험이 지킨다).
- `pipeline/engine_bundle.py`의 원본 기록 규칙: 엔진 묶음이 읽는 모듈이 import될 때 catalog 파일을 읽으면 안 된다. 새 모듈은 기준 얼굴 기록 등을 함수 안에서 늦게 읽는다(`motion_graphics.reference()`처럼).
- 부위 id(이 계획 전체에서 같은 이름): `eyes` `brows` `mouth` `cheeks` `head` `arm_L` `arm_R` `body` `mark:<마크 이름>` `graphic:<그림 이름>`, 범위 칩에서만 묶음 id `mark`(모든 기호)·`graphic`(모든 새 그림). 화면 이름: 눈, 눈썹, 입, 볼, 고개, 팔 왼쪽, 팔 오른쪽, 몸, 기호 <라벨>, 새 그림 <이름>.
- 지시서 크기 이름: `half` `mark` `double` `head`(기호의 ½, 기호만큼, 기호의 2배, 머리만큼). 움직임 이름: `rise` `fall` `stay` `spread` `shake`(솟아오름, 떨어짐, 제자리, 퍼짐, 흔들림).
- 지시서 AI 호출: effort `low`, 최대 토큰 4000. 만들기 호출은 지금 설정 그대로.
- 새 그림의 종류: `mark`(기호: 기본 자리 `spot`·`[0, 0]`, 기본 크기 `mark` = 기존 기호 크기의 가운데 값) / `effect`(효과: 영역 상자 = 보이는 전체 범위).
- 기호 크기 허용: 고른 크기의 ±25%. 효과: 보이는 범위가 상자 안, 폭이나 높이가 상자의 75% 이상. 캔버스가 이긴다(줄어든 그림은 경고). 그림이 아닌 타이밍 막대: 6프레임 넘게 다르면 경고.
- 자리(`at`)·영역(`box`)은 기준점에서 그 얼굴의 r 단위, y는 아래가 +. 서버는 기준 얼굴(`motion_graphics.reference()`)에서 맞춘다.

## Review Focus

1. 화면이 보낸 지시서에 모르는 부위·기준점·크기·움직임, 범위 밖 길이, `from > to`가 있으면 → 400과 한국어 이유, AI는 부르지 않는다(돈 안 듦). (Task 3 시험)
2. 베이스를 고른 지시서의 길이가 베이스 길이와 다르면 → 베이스 길이를 쓰고 고친 곳에 적는다(거절 아님). (Task 4 시험)
3. AI가 지시서와 다른 이름으로 그림을 그리면 → 그 그림은 남기고 「지시서에 없는 그림」·「지시서의 그림 빠짐」 경고, 지시서 값은 이름이 같은 그림에만 맞춘다. (Task 4 시험)
4. 되돌리기를 눌렀는데 비교할 이전 것(이전 시안 파일이 50개 밖으로 지워짐, 베이스 모션이 지워짐)이 없으면 → 400 「비교할 이전 시안이 없습니다」, 새 시안을 만들지 않는다. (Task 6 시험)
5. 이 계획 전에 만든 시안(지시서·범위 밖 변경 없음)에서 「이어서 고치기」나 미리보기를 하면 → 지금처럼 동작한다(없는 칸은 없음으로 읽는다). (Task 6 시험)

---

### Task 1: 부위 판정 (`motion_parts`)

**Files:**
- Create: `pipeline/motion_parts.py`
- Test: `tests/test_motion_parts.py`

**Interfaces:**
- Produces:
  - `FIXED = ("eyes", "brows", "mouth", "cheeks", "head", "arm_L", "arm_R", "body")`, `GROUPS = ("mark", "graphic")`
  - `label(part: str) -> str` — 화면 이름(위 Global Constraints). `mark:<x>`는 `기호 ` + `rig_pose.MARK_LABELS[x]`.
  - `part_of_track(name: str) -> str | None` — 모션 트랙(뼈·파트·색 역할) 이름의 부위. 든 아이템 트랙(`motion_edit.HELD`)은 `None`(늘 다시 깔림).
  - `in_scope(part: str, scope: list[str]) -> bool` — `mark:x`는 scope에 `mark` 또는 `mark:x`가 있으면 참, `graphic:x`도 같게.
  - `changed_parts(before: Motion, after: Motion) -> list[str]` — 바뀐 부위, `FIXED` 순서 다음 `mark:`·`graphic:` 이름 순.

- [ ] **Step 1: Write the failing tests**

```python
import motions, motion_parts
from rig_model import Motion, Track, BoneMotion

def test_tracks_are_sorted_into_parts():
    cases = {"g_flame_0": "graphic:flame", "anger": "mark:anger", "sweat_drops": "mark:sweat",
             "heart_eyes": "eyes", "lids": "eyes", "pupils": "eyes", "brows": "brows", "mouth": "mouth",
             "teeth": "mouth", "cheeks": "cheeks", "flush": "cheeks", "head": "head", "features": "head",
             "upperarm_L": "arm_L", "forearm_R": "arm_R", "root": "body", "tail0": "body", "confetti00": "body"}
    for name, part in cases.items():
        assert motion_parts.part_of_track(name) == part, name
    for held in motion_parts.motion_edit.HELD:
        assert motion_parts.part_of_track(held) is None

def test_every_track_of_the_code_motions_has_a_part():
    for m in motions.ALL.values():
        for name in [*m.bones, *m.morphs, *m.opacity, *m.tints]:
            part = motion_parts.part_of_track(name)
            assert part is None or part in motion_parts.FIXED or part.startswith(("mark:", "graphic:")), (m.name, name)

def test_a_motion_against_itself_changes_nothing_and_a_mouth_key_changes_the_mouth():
    angry = motions.ALL["angry"]
    assert motion_parts.changed_parts(angry, angry) == []
    # (an edit with one mouth key over angry, built with motion_edit.build: only "mouth" changed)
    ...

def test_scope_groups_take_every_mark_and_graphic():
    assert motion_parts.in_scope("mark:anger", ["mark"]) and motion_parts.in_scope("graphic:flame", ["graphic:flame"])
    assert not motion_parts.in_scope("graphic:flame", ["mark", "mouth"])
```

`...`의 시험: `motion_edit.clean_edit`으로 `{"frames": angry.frames, "face_span": [4, angry.frames - 6], "keys": [{"frame": 20, "pose": {"smile": 0.8}}, ...]}`을 정리하고 `motion_edit.build(edit, angry, "t")`로 만든 모션을 `angry`와 비교하면 `["mouth"]`. 같은 방법으로 `marks: [{"name": "exclaim", "frame": 10}]`만 더하면 `["mark:exclaim"]`.

- [ ] **Step 2: Run them to see them fail** — `.venv/bin/python -m pytest tests/test_motion_parts.py -q` → `ModuleNotFoundError: motion_parts`

- [ ] **Step 3: Implement `pipeline/motion_parts.py`**

`part_of_track`의 판정 순서(앞이 이긴다):
1. `motion_graphics.GRAPHIC_PART`에 맞으면 `graphic:<그림>`.
2. `motion_edit.HELD`면 `None`.
3. 기호 파트(`rig_pose.MARK_CLIPS`의 각 마크 파트 목록)면 `mark:<마크>`. 한 파트가 여러 마크에 있으면 `MARK_CLIPS` 순서의 앞 것.
4. 눈 효과 파트(`rig_pose.EFFECTS`의 파트 목록)면 `eyes`.
5. 팔: `upperarm_<s>` `forearm_<s>`, `motions.ARM_FRONT_TRACKS[s]`의 세 파트 → `arm_<s>`.
6. 몸: `root`, 그리고 `tail` `acc_ear` `confetti` `spine` `hip` `leg` `thigh` `shin` `foot`로 시작하는 이름 → `body`.
7. 고개: `head` `features` `ears` `nose` `back_hair` → `head`.
8. 나머지는 `face_channels.region_of(name)`(eyes·brows·mouth·cheeks·head).

`test_every_track_of_the_code_motions_has_a_part`가 6·7에 없는 몸 트랙을 찾아 주면 6·7에 더한다(눈으로 떨어지면 안 되는 이름). 더한 이름은 위 `cases`에도 더한다.

`changed_parts`: 두 모션의 모든 트랙(뼈의 translate·rotate·scale, morph, opacity, tint)을 정규화한 시간 61점(`t = i/60`, 각 모션의 `frames`에 곱해 반올림한 프레임)에서 읽어 비교한다. 한 점의 차이는 이웃 ±1프레임의 값 중 가장 가까운 것과의 차이로 본다(1프레임 이동은 바뀐 것이 아님). 한쪽에만 있는 트랙은 다른 쪽을 쉬는 값(뼈 0·0·100, morph 0, opacity `face_channels.rest_opacity(part)`, tint 0)으로 본다. 문턱: rotate 2°, translate 1.5 px, scale 3%, morph 0.05, opacity 5, tint 0.05. 그 밖에 `graphic:<x>`는 두 모션의 `graphics` 정의(`name`이 같은 것의 `pieces`)가 다르면 바뀐 것이다.

- [ ] **Step 4: Run them to pass** — 같은 명령, PASS
- [ ] **Step 5: Commit** — `git add pipeline/motion_parts.py tests/test_motion_parts.py && git commit -m "Motion maker: a made motion's tracks are told apart by face part, arm, body, mark and graphic"`

---

### Task 2: 감정의 영역 키와 한 부위 되돌리기

**Files:**
- Modify: `pipeline/motion_edit.py` (`_range`, `vocabulary`, `clean_edit`의 키 정리)
- Modify: `pipeline/motion_parts.py` (`revert_part`)
- Modify: `pipeline/motion_ai.py` (지시문의 어휘 설명 한 줄)
- Test: `tests/test_motion_edit.py`, `tests/test_motion_parts.py`

**Interfaces:**
- Consumes: Task 1의 `part_of_track`, `in_scope`.
- Produces:
  - 편집 층 키 이름 `expr:<감정>@<영역>`(영역은 `face_channels.REGIONS`)을 `clean_edit`이 받는다. 값 범위 0..1.
  - `motion_parts.revert_part(edit: dict, part: str, previous: dict | None, base: Motion | None) -> dict` — 정리된 편집 층에서 그 부위만 이전 것으로 돌린 편집 층(정리 전; 부르는 쪽이 `clean_edit`을 다시 돌린다). `previous`는 이전 시안의 정리된 편집 층, 이전이 베이스면 `None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_feeling_may_be_keyed_on_one_region():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
        {"frame": 20, "pose": {"expr:angry@mouth": 0.7, "expr:angry@eyes": 0.4}}]}, None)
    assert edit["keys"][1]["pose"] == {"expr:angry@mouth": 0.7, "expr:angry@eyes": 0.4} and not fixes
    with pytest.raises(ValueError, match="모르는 채널"):
        motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
            {"frame": 20, "pose": {"expr:angry@toes": 1}}]}, None)

def test_reverting_the_mouth_over_a_base_keeps_the_rest_of_the_new_face():
    # edit: angry base, keys with "expr:happy": 0.8 and "smile": 0.5 at 30; drop ["mouth"]
    # revert_part(edit, "mouth", None, angry): smile gone, "expr:happy" split into @eyes @brows @cheeks @head (and
    # @skin) at 0.8, "mouth" out of drop; built, changed_parts(angry, built) has no "mouth"
    ...

def test_reverting_a_graphic_from_a_draft_takes_the_draft_graphic():
    # previous has graphic flame (anchor top), the new edit flame at forehead and spark: revert "graphic:flame"
    # gives flame as previous has it and keeps spark; revert "graphic:spark" leaves spark out
    ...
```

- [ ] **Step 2: Run them to fail** — `.venv/bin/python -m pytest tests/test_motion_edit.py tests/test_motion_parts.py -q -k "region or revert"` → FAIL (`모르는 채널·표정: expr:angry@mouth`, `revert_part` 없음)

- [ ] **Step 3: Implement**

- `_range`: `expr:<감정>@<영역>`에서 감정이 `FEELINGS`에 있고 영역이 `fc.REGIONS`에 있으면 `(0.0, 1.0)`. `@lips`·`@skin`은 받지 않는다(AI 어휘에 넣지 않음).
- `vocabulary()`에 `"regions": list(fc.REGIONS)`. `motion_ai`의 지시문 어휘 설명에 「`expr:<feeling>@<region>`은 그 영역에만 감정을 준다(regions: eyes, brows, mouth, cheeks, head)」 한 줄.
- `revert_part`(얼굴 영역 `eyes`·`brows`·`mouth`·`cheeks`·`head`):
  1. 새 편집 층의 키마다 그 영역의 채널(`fc.region_of(ch) == 영역`)과 `expr:x@영역`을 뺀다. 영역 없는 `expr:x: w`는 다른 네 영역의 `expr:x@r: w`(그 키에 이미 있는 `@r`는 그대로)와, 영역이 `cheeks`가 아니면 `expr:x@skin: w`로 나눈다. (`@skin`은 이 함수만 쓰고, `clean_edit`은 `@skin`을 `revert_part`가 쓴 것으로만 받는다: `_range`에서 `@skin`을 받되 `vocabulary`·지시문에는 넣지 않는다.)
  2. 이전이 시안이면, 새 키와 이전 키의 프레임을 합친 각 프레임에, 이전 편집 층을 그 프레임에서 읽은 그 영역의 값(`motion_edit._sample`)을 넣는다(영역 없는 감정은 `@영역`으로). 원래 키 프레임에서 값이 이전 것과 같아야 한다.
  3. 이전이 베이스면, 새 편집 층의 `drop`에서 `part_of_track(이름) == 영역`인 이름을 뺀다(베이스 트랙이 남는다).
  4. `eyes`면 눈 효과(`effects`)도 이전 것으로(베이스면 `[]`).
- `arm_L`·`arm_R`: `arms` 키에서 그 쪽 두 값을 빼고 이전 것의 그 쪽 값을 2와 같은 방법으로 넣는다. 베이스면 `drop`에서 그 쪽 트랙을 뺀다.
- `body`: `gestures`를 이전 것으로(베이스면 `[]`, `drop`에서 몸 트랙을 뺀다).
- `mark:x`: `marks`에서 이름 x를 빼고 이전 것의 x를 넣는다(베이스면 `drop`에서 x의 파트를 뺀다).
- `graphic:x`: `graphics`에서 x를 빼고 이전 것의 x를 넣는다(베이스면 `drop`에서 x를 뺀다).

- [ ] **Step 4: Run to pass** — 같은 명령 PASS, 그리고 `.venv/bin/python -m pytest tests/test_motion_edit.py tests/test_motion_ai.py -q` PASS
- [ ] **Step 5: Commit** — `"Motion maker: a feeling may be keyed on one region of the face, and one part of a draft goes back to what it was"`

---

### Task 3: 지시서 형식과 검사 (`motion_brief`)

**Files:**
- Create: `pipeline/motion_brief.py`
- Modify: `tools/motion_graphics_reference.py` (`measure`에 `"head"` 더함), `catalog/motion_graphics_reference.json`(도구로 다시 씀)
- Test: `tests/test_motion_brief.py`, `tests/test_motion_graphics.py`(기준 기록 시험이 새 칸을 본다)

**Interfaces:**
- Consumes: Task 1의 부위 id.
- Produces:
  - `SIZES = ("half", "mark", "double", "head")`, `MOVES = ("rise", "fall", "stay", "spread", "shake")`, `TOLERANCE = 0.25`, `TIMING_SLACK = 6`
  - `KINDS = ("mark", "effect")`
  - `BRIEF_SCHEMA` — AI 답 형식. 모든 칸 필수, `additionalProperties: false`(2단계 GRAPHICS_SCHEMA와 같은 이유):
    `{parts: [str], frames: int, graphics: [{name, what, kind, anchor, at: [x, y], box: [x0, y0, x1, y1], size, move, count, from, to}], timeline: [{target, from, to}], note: str}`. `parts`가 `[]`면 전체. `timeline.target`은 부위 id(그림은 `graphic:<이름>`). 종류에 쓰이지 않는 칸(기호의 `box`, 효과의 `size`·`at`)은 검사하지 않고 그대로 둔다.
  - `clean_brief(brief: object, base: Motion | None) -> tuple[dict, list[str]]` — 화면이 보낸(또는 AI가 준) 지시서 검사. 형식·이름이 틀리면 `ValueError`(한국어). 고친 것(길이를 베이스 길이로, `from`·`to`를 길이 안으로)은 두 번째 값.
  - `clean_scope(scope: object) -> list[str]` — `{"mode": "all"|"parts", "parts": [...]}` → 부위 목록(`all`이면 `[]`). 틀리면 `ValueError`.
  - `size_target(size: str) -> float` — r 단위 목표 크기: `half` 0.5×`markMid`, `mark` `markMid`, `double` 2×`markMid`, `head` 기준 기록의 `head`.
  - `default_graphic(name: str, what: str, kind: str, frames: int) -> dict` — 화면의 「+ 새 그림」과 종류 바꾸기의 시작값: 기호 `spot`·`at [0, 0]`·`size mark`, 효과 `spot`·`box`(`at` 둘레 `size_target("double")` 크기의 정사각형), `move stay`, `count 1`, 전체 구간.
  - `brief_text(brief: dict) -> str` — AI에게 갈 영어 글(부위·길이·그림마다의 종류와 값을 r 단위로 풀어 씀: 기호는 자리와 크기, 효과는 「이 상자 안에서 보이게」).

- [ ] **Step 1: Write the failing tests**

```python
GOOD = {"parts": ["mouth", "graphic:flame"], "frames": 60, "note": "",
        "graphics": [{"name": "flame", "what": "불꽃", "kind": "effect", "anchor": "top", "at": [0, 0],
                      "box": [-2.0, -6.0, 2.0, 0.5], "size": "mark", "move": "rise", "count": 1, "from": 10, "to": 48},
                     {"name": "note", "what": "음표", "kind": "mark", "anchor": "spot", "at": [0, 0],
                      "box": [0, 0, 0, 0], "size": "mark", "move": "stay", "count": 1, "from": 20, "to": 40}],
        "timeline": [{"target": "eyes", "from": 4, "to": 54}, {"target": "graphic:flame", "from": 10, "to": 48}]}

def test_a_good_brief_is_kept():
    assert motion_brief.clean_brief(GOOD, None) == (GOOD, [])

@pytest.mark.parametrize("change, said", [
    ({"parts": ["toes"]}, "부위"), ({"frames": 200}, "길이"), ({"frames": 10}, "길이"),
    ({"graphics": [{**GOOD["graphics"][0], "anchor": "chin"}]}, "기준점"),
    ({"graphics": [{**GOOD["graphics"][1], "size": "huge"}]}, "크기"),
    ({"graphics": [{**GOOD["graphics"][0], "kind": "sticker"}]}, "종류"),
    ({"graphics": [{**GOOD["graphics"][0], "box": [2, 0, -2, 1]}]}, "영역"),
    ({"graphics": [{**GOOD["graphics"][0], "box": [-30, -6, 2, 0]}]}, "영역"),
    ({"graphics": [{**GOOD["graphics"][1], "at": [0, 40]}]}, "자리"),
    ({"graphics": [{**GOOD["graphics"][0], "move": "dance"}]}, "움직임"),
    ({"graphics": [{**GOOD["graphics"][0], "from": 50, "to": 10}]}, "구간"),
    ({"graphics": [{**GOOD["graphics"][0], "name": "Flame!"}]}, "이름"),
    ({"timeline": [{"target": "toes", "from": 1, "to": 2}]}, "부위"),
])
def test_a_wrong_brief_is_refused(change, said):
    with pytest.raises(ValueError, match=said):
        motion_brief.clean_brief({**GOOD, **change}, None)

def test_over_a_base_the_length_is_the_bases():
    angry = motions.ALL["angry"]
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": 30}, angry)
    assert brief["frames"] == angry.frames and any("베이스 길이" in f for f in fixes)

def test_sizes_are_in_r_from_the_reference():
    ref = motion_graphics.reference()
    assert motion_brief.size_target("double") == pytest.approx(2 * ref["markMid"])
    assert ref["markMid"] < ref["markMax"] and ref["head"] > ref["markMax"]  # (the middle mark; the head's width)

def test_a_new_graphic_starts_as_its_kind_does():
    mark = motion_brief.default_graphic("note", "음표", "mark", 60)
    assert (mark["anchor"], mark["at"], mark["size"]) == ("spot", [0, 0], "mark")
    effect = motion_brief.default_graphic("cloud", "먹구름", "effect", 60)
    x0, y0, x1, y1 = effect["box"]
    assert x1 - x0 == pytest.approx(motion_brief.size_target("double")) and (effect["from"], effect["to"]) == (0, 60)
```

- [ ] **Step 2: Run to fail** — `.venv/bin/python -m pytest tests/test_motion_brief.py -q` → `ModuleNotFoundError`

- [ ] **Step 3: Implement**
  - `parts`가 받는 것: `FIXED`, 묶음 `mark`·`graphic`, `mark:<rig_pose.MARK_CLIPS의 이름>`, `graphic:<NAME에 맞는 이름>`.
  - 길이 범위는 `motion_edit.FRAMES`(30..120). 그림 이름은 `motion_graphics.NAME`, 기준점은 `motion_graphics.ANCHORS`, `count` 1..`motion_graphics.MAX_PIECES`, 그림 수 `motion_graphics.MAX_GRAPHICS`까지, `what` 60자, `note` 300자.
  - 기호의 `at`: 두 값 모두 `|v| ≤ motion_graphics.COORD`(8r). 효과의 `box`: `x0 < x1`, `y0 < y1`, 네 값 모두 `|v| ≤ COORD + MOVE`(20r).
  - `measure`에 `"head": (head_box 폭) / r`(`rig.geometry["head_box"]`의 형식을 보고 폭을 읽는다)과 `"markMid"`(기호 크기 `sizes`의 가운데 값, 개수가 짝수면 가운데 두 값의 평균)를 더하고 `.venv/bin/python tools/motion_graphics_reference.py`로 기록을 다시 쓴다.
  - `motion_brief`는 import할 때 파일을 읽지 않는다(`motion_graphics.reference()`를 함수 안에서 부름).

- [ ] **Step 4: Run to pass** — `.venv/bin/python -m pytest tests/test_motion_brief.py tests/test_motion_graphics.py -q` PASS
- [ ] **Step 5: Commit** — `"Motion maker: a brief of the parts, the length, and each new mark's place and size or each effect's area, with its move and timing, is checked"`

---

### Task 4: 지시서에 맞추기와 지시서 경고

**Files:**
- Modify: `pipeline/motion_brief.py` (`apply_brief`, `brief_warnings`)
- Modify: `pipeline/motion_graphics.py` (공개 함수 `graphic_size`, `fit_graphic`, `clean_piece_keys`; `graphic_warnings(m, sized=frozenset())`)
- Modify: `pipeline/motion_style.py` (`style_warnings(m, ranges=None, sized=frozenset())`가 `graphic_warnings`로 넘김)
- Test: `tests/test_motion_brief.py`, `tests/test_motion_graphics.py`

**Interfaces:**
- Consumes: Task 3의 `clean_brief`, `size_target`, `TOLERANCE`, `TIMING_SLACK`; Task 1의 `part_of_track`.
- Produces:
  - `motion_graphics.graphic_size(graphic: dict, frames: int) -> float` — 지금 `_warn_graphic`의 「한 번에 보이는 가장 큰 크기」(r)를 키(`values_at`)로 잰 것. `_warn_graphic`도 이것을 쓴다.
  - `motion_graphics.graphic_extent(graphic: dict, frames: int) -> tuple[float, float, float, float] | None` — 기준 얼굴에서 보이는(`SEEN` 이상) 모든 프레임의 조각 상자를 합친 범위, 기준점에서 r 단위 `(x0, y0, x1, y1)`. 한 번도 안 보이면 `None`.
  - `motion_graphics.graphic_shifted(graphic: dict, dx: float, dy: float) -> dict` — 모든 키의 `x`·`y`에 더함(r).
  - `motion_graphics.fit_graphic(graphic, frames, fixes) -> dict` — 지금 `_fit`의 공개 이름.
  - `motion_graphics.clean_piece_keys(keys, frames, fixes, where) -> list` — `clean_graphics`가 조각의 키에 하는 정리(범위·끝 숨김·퍼짐)를 그대로.
  - `motion_brief.prepare(answer: dict, brief: dict) -> dict` — 정리 전의 AI 답에 길이·기준점을 넣은 것(`frames` = 지시서 길이; 이름이 같은 그림의 `anchor` = 지시서 값). 바꾼 것은 `clean_edit` 뒤 `apply_brief`의 고친 곳과 함께 적히도록 `answer["_brief_fixes"]`가 아니라 두 번째 반환값으로: `prepare(answer, brief) -> tuple[dict, list[str]]`.
  - `motion_brief.apply_brief(edit: dict, brief: dict) -> tuple[dict, list[str]]` — 정리된 편집 층의 그림을 지시서 크기·타이밍에 맞춘 것과 고친 곳.
  - `motion_brief.brief_warnings(motion: Motion, edit: dict, brief: dict) -> list[str]`
  - `motion_brief.sized(brief) -> frozenset[str]` — 크기를 지시서가 정한 그림 이름들(「기존 기호보다 큽니다」 경고를 내지 않음).

- [ ] **Step 1: Write the failing tests**

```python
def test_a_mark_takes_the_briefs_place_and_size():
    # a small graphic drawn as kind "mark", size "double", at [1.0, -0.5]: graphic_size within [0.75, 1.25] x
    # size_target("double"), its first seen centre within 0.1r of [1.0, -0.5]; "크기" and "자리" in fixes; a mark
    # already within is left as it is (no fix)
    ...

def test_an_effect_is_brought_into_its_area():
    # the flame sample (tests/motion_graphics_samples.py) cleaned, kind "effect", box [-2, -6, 2, 0.5]:
    # graphic_extent within the box (1e-6), and its width or height at least 0.75 of the box's; a box twice the
    # extent grows it, a box half of it shrinks it; the extent's centre is the box's centre
    ...

def test_the_canvas_wins_over_the_size_and_says_so():
    # brief size "head" at anchor "top": the graphic is shrunk to fit; brief_warnings has "고른 크기보다 작음"
    ...

def test_a_graphic_is_hidden_outside_its_brief_span():
    # brief from 20 to 40: every piece's show is 0 before 18 and after 42 (values_at), and the pops still take
    # SHOW_FRAMES (clean_piece_keys); a graphic never seen within the span warns "구간 안에서 보이지 않음"
    ...

def test_prepare_sets_the_length_and_the_anchors_by_name():
    answer = {"frames": 90, "face_span": [4, 84], "keys": [], "graphics": [{"name": "flame", "anchor": "top", ...}]}
    out, fixes = motion_brief.prepare(answer, GOOD)
    assert out["frames"] == 60 and out["graphics"][0]["anchor"] == "forehead" and len(fixes) == 2

def test_graphics_the_brief_does_not_name_are_kept_and_warned():
    # the answer draws "fire" not "flame": kept, brief_warnings has "지시서에 없는 그림 fire" and "지시서의 그림 flame 빠짐"
    ...

def test_moves_and_counts_off_the_brief_only_warn():
    # flame rises in the sample: move "fall" warns "움직임", count 3 warns "개수"; "rise" and 1 warn nothing
    ...

def test_a_timeline_bar_off_by_more_than_six_frames_warns():
    # timeline eyes 4..54 vs a motion whose eye tracks leave rest at 20: warns; at 8: does not
    ...

def test_a_sized_graphic_is_not_called_big():
    # graphic_warnings(m, sized={"flame"}) has no "기존 기호보다 큽니다" for flame, without sized it has
    ...
```

움직임 판정(`brief_warnings`): 그림의 조각 중심(기준 얼굴 px)을 처음 보이는 프레임과 마지막 보이는 프레임에서 잰다. `rise` 위로 0.5r 넘게, `fall` 아래로 0.5r 넘게, `stay` 어느 쪽으로도 0.5r 이하, `spread` 보이는 조각끼리의 평균 거리가 0.5r 넘게 늚, `shake` 회전 또는 x의 방향이 두 번 넘게 바뀜. 개수: 가장 많이 함께 보이는 조각 수. 그림이 아닌 타이밍 막대: 그 부위 트랙(`part_of_track`)이 쉬는 값을 처음 떠나는 프레임과 마지막으로 돌아오는 프레임이 지시서 `from`·`to`와 `TIMING_SLACK` 넘게 다르면 경고.

- [ ] **Step 2: Run to fail** — `.venv/bin/python -m pytest tests/test_motion_brief.py tests/test_motion_graphics.py -q` → FAIL
- [ ] **Step 3: Implement** — 기호: `_scaled`(모양·피벗·움직임을 기준점 둘레로 함께 키움)로 크기를 맞추고, 처음 보이는 프레임의 중심이 `at`에 오게 `graphic_shifted`. 효과: `graphic_extent`를 재서 배율 `s = min(상자 폭 / 범위 폭, 상자 높이 / 범위 높이)`를, 범위가 상자 밖으로 나가거나 폭·높이가 모두 상자의 75% 미만일 때만 쓰고(`_scaled`), 범위의 가운데를 상자의 가운데로 `graphic_shifted`. 둘 다 그 뒤 `fit_graphic`(캔버스가 이김). 타이밍은 `from-2`·`to+2` 밖의 키를 빼고 그 두 프레임에 `values_at`의 자세로 `show: 0` 키를 넣은 뒤 `clean_piece_keys`.
- [ ] **Step 4: Run to pass** — 같은 명령 PASS, `.venv/bin/python -m pytest tests/test_motion_style.py tests/test_motion_edit.py -q` PASS
- [ ] **Step 5: Commit** — `"Motion maker: new graphics take the brief's size and timing, and what is off the brief is warned of"`

---

### Task 5: AI의 지시서 호출과 지시서를 담은 만들기

**Files:**
- Modify: `pipeline/motion_ai.py`
- Modify: `pipeline/motion_edit.py` (편집 층 `reasons`)
- Modify: `catalog/motion_create_examples.json` (예시마다 `brief`)
- Test: `tests/test_motion_ai.py`, `tests/test_motion_edit.py`

**Interfaces:**
- Consumes: Task 3의 `BRIEF_SCHEMA`, `clean_brief`, `brief_text`; Task 1의 `label`.
- Produces:
  - `motion_ai.BRIEF_EFFORT = "low"`, `motion_ai.BRIEF_MAX_TOKENS = 4000`
  - `motion_ai.ask_brief(request, base, images, style="reuse", scope=None, previous_brief=None) -> {"brief", "usage", "mode"}` — `brief`는 AI 답 그대로(검사는 부르는 쪽이 `clean_brief`로). `scope`는 부위 목록(`[]`/None: 범위 없음), `previous_brief`는 이어서 고칠 시안의 지시서.
  - `motion_ai.generate(request, base, images, style="reuse", previous=None, brief=None, scope=None)` — `brief`가 있으면 `brief_text`와 「지시서를 따른다」, `scope`(또는 `brief["parts"]`)가 있으면 「이 부위만 고치고, 다른 부위는 자연스럽게 이어지는 데 꼭 필요한 만큼만; 바꾼 다른 부위는 `reasons`에 부위마다 이유를 적어라」를 요청에 넣는다.
  - 편집 층 `reasons: [{part, why}]`(EDIT_SCHEMA에 옵셔널 칸). `clean_edit`은 모르는 부위의 줄을 빼고 고친 곳에 적고, `why`를 200자로 자른다.
  - `_ask_api(system, content, model, effort, schema=None, max_tokens=None)`, `_ask_claude_code(system, content, model, effort, schema=None)` — 지금 동작이 기본값(만들기 스키마·설정의 최대 토큰).

- [ ] **Step 1: Write the failing tests**

```python
def test_the_brief_is_asked_short_and_low(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)  # (the fake answers its edit as the brief here)
    out = motion_ai.ask_brief("불꽃이 솟는 모션", motions.ALL["angry"], None, scope=["graphic"])
    kw = calls[0]
    assert kw["max_tokens"] == 4000 and kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"]["schema"] == motion_brief.BRIEF_SCHEMA
    assert len(kw["system"]) < len(motion_ai.system_text()) / 2  # (the brief's own short system text)
    assert "graphic" in kw["messages"][0]["content"][-1]["text"] and out["brief"] == BRIEF

def test_the_brief_and_the_scope_go_with_the_make(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, brief=GOOD_BRIEF, scope=["mouth"])
    text = calls[0]["messages"][0]["content"][-1]["text"]
    assert motion_brief.brief_text(GOOD_BRIEF) in text and "reasons" in text and "mouth" in text

def test_the_fake_connection_answers_each_examples_brief(monkeypatch):
    monkeypatch.setenv("MOTION_AI", "fake")
    out = motion_ai.ask_brief("아무 말", motions.ALL["angry"], None)
    assert motion_brief.clean_brief(out["brief"], motions.ALL["angry"])[0]["graphics"][0]["name"] == "flame"

def test_reasons_are_kept_for_known_parts_only():
    edit, fixes = motion_edit.clean_edit({..., "reasons": [{"part": "eyes", "why": "불꽃에 맞춰 찡그림"},
                                                           {"part": "toes", "why": "x"}]}, None)
    assert edit["reasons"] == [{"part": "eyes", "why": "불꽃에 맞춰 찡그림"}] and any("toes" in f for f in fixes)
```

Claude Code 쪽도 같은 것을 시험한다: `fake_claude`로 `ask_brief`를 부르면 `--json-schema`가 `BRIEF_SCHEMA`이고 `--effort`가 `low`.

- [ ] **Step 2: Run to fail** — `.venv/bin/python -m pytest tests/test_motion_ai.py tests/test_motion_edit.py -q -k "brief or reasons"` → FAIL
- [ ] **Step 3: Implement** — 지시서 지시문(`brief_system_text()`)은 `system_text()`에서 다음만 가져온 짧은 글: 스타일 한 단락, 어휘의 이름 목록(채널·감정·기호·효과·몸짓, 값 범위 없이), 기준점 설명(`ANCHOR_ABOUT`), 크기 이름과 r 크기, 움직임 이름, 부위 id 목록과 뜻, 길이 범위. 「지시서만 쓰고 모션은 만들지 않는다, 요청에 없는 것은 넣지 않는다, `parts`는 scope가 주어졌으면 그것을 그대로」. 사용 기록(`_log_usage`)에 지시서 호출도 같은 형식으로 남는다. 예시 4개에 `brief`를 더한다(불꽃 예시: 위 `GOOD`와 같은 값, 나머지는 그림 없이 `parts`·`frames`·`timeline`만).
- [ ] **Step 4: Run to pass** — `.venv/bin/python -m pytest tests/test_motion_ai.py tests/test_motion_edit.py -q` PASS
- [ ] **Step 5: Commit** — `"Motion maker: Claude first answers a short brief of the request, and a make follows the brief and its parts"`

---

### Task 6: 서버 — 지시서 작업, 지시서를 맞춘 만들기, 범위 밖 변경, 되돌리기

**Files:**
- Modify: `tools/studio_server.py`
- Test: `tests/test_motion_create_server.py`

**Interfaces:**
- Consumes: Task 1~5의 모든 공개 함수.
- Produces (HTTP):
  - `POST /api/motion-brief {request, base?, images?, style?, scope?, fromDraft?, selection}` → 202 작업(`action: "brief"`, 만들기와 같은 전용 큐; 만들기나 지시서가 돌고 있으면 409) → `result: {"brief", "fixes", "usage", "mode", "face", "fresh"}`. `brief`는 `clean_brief`를 거친 것. `face`는 `face_of(catalog, selection)` → `{"canvas": [w, h], "r", "anchors": {이름: [x, y]}, "sizes": {크기 이름: size_target 값}}`(보고 있는 아바타의 얼굴 아이템 리그 `geometry["marks"]`, px; 미리보기와 같은 머리 상자 `catalog_rig.reference_head_box`로). `fresh`는 이 지시서에서 새로 생기는 그림 이름들(베이스·이전 시안에 없는 것: 화면이 이것만 프리뷰에서 편집). `fromDraft`면 그 시안의 지시서를 `previous_brief`로.
  - `POST /api/motion-create`에 `brief?`(`clean_brief`, 400 on ValueError), `scope?`(`clean_scope`). 둘 다 `create_inputs`로만 간다.
  - 만들기 결과와 시안 파일에 `brief`(없으면 null), `scope`(부위 목록), `outside: [{"part", "label", "why"}]`, `compare: {"draft": id} | {"base": name} | null`이 더해진다.
  - `POST /api/motion-create/revert {draftId, part}` → 200 새 시안의 결과(만들기 결과와 같은 모양, `usage` 0, `from` = 그 draftId, `revertOf` = part). AI를 부르지 않으므로 작업이 아니다.
  - `MOTION_POSTS`에 두 경로를 더한다(Origin·JSON 검사).

- [ ] **Step 1: Write the failing tests** (`server` 고정물, `MOTION_AI=fake`)

```python
def test_a_brief_is_a_job_of_the_makers_queue(server):
    job = server.post("/api/motion-brief", {"request": "불꽃", "base": "angry", "selection": SELECTION}, expect=202)
    done = server.wait(job["id"])
    assert done["state"] == "done" and done["result"]["brief"]["graphics"][0]["name"] == "flame"
    assert set(done["result"]["face"]) == {"canvas", "r", "anchors", "sizes"} and done["result"]["fresh"] == ["flame", "note"]

def test_the_face_of_the_reference_avatar_is_the_reference_record():
    # face_of for the reference face item (motion_graphics.reference()["face"]) gives its r and anchors within 0.5 px
    ...

def test_a_wrong_brief_or_scope_is_refused_before_asking(server, monkeypatch):
    asked = []
    monkeypatch.setattr(motion_ai, "generate", lambda *a, **k: asked.append(1))
    for body in ({"request": "x", "brief": {**GOOD_BRIEF, "parts": ["toes"]}},
                 {"request": "x", "scope": {"mode": "parts", "parts": ["toes"]}},
                 {"request": "x", "scope": {"mode": "some"}}):
        assert server.post("/api/motion-create", body, expect=400)["error"]
    assert asked == []

def test_a_make_with_a_brief_keeps_it_and_says_what_changed_outside(server):
    # base angry, brief GOOD_BRIEF with parts ["graphic:flame"]: the fake's flame answer also changes eyes ->
    # result["outside"] == [{"part": "eyes", "label": "눈", "why": <the answer's reason or "">}], compare base angry
    ...

def test_no_scope_no_outside(server):
    # a make with no scope and no brief, and one with brief parts [] -> outside == []
    ...

def test_reverting_a_part_makes_a_new_draft_without_asking(server, monkeypatch):
    # make as above, then revert "eyes": 200, new draftId, usage 0, from = the first, revertOf "eyes",
    # outside no longer has eyes; motion_ai.generate not called
    ...

def test_reverting_with_nothing_to_compare_is_refused(server, monkeypatch):
    # the compared draft's file removed (or the base gone from all_motions) -> 400 "비교할 이전 시안이 없습니다"
    ...

def test_a_draft_kept_before_briefs_still_goes_on_and_previews(server):
    # a draft file written without brief/scope/outside/compare: fromDraft make and preview work, brief job with
    # fromDraft asks with previous_brief None
    ...
```

- [ ] **Step 2: Run to fail** — `.venv/bin/python -m pytest tests/test_motion_create_server.py -q -k "brief or scope or outside or revert or before_briefs"` → FAIL
- [ ] **Step 3: Implement**
  - `new_job`: `action` `"brief"`도 `create_work`로. `create_going`은 `create`·`brief` 둘 다. `worker`는 `brief`에 `run_brief`.
  - `run_create` 순서: 답 → (지시서가 있으면) `motion_brief.prepare` → `clean_edit` → (지시서) `apply_brief` → `build` → `style_warnings(motion, sized=motion_brief.sized(brief))` + (지시서) `brief_warnings` → 범위 밖 변경 → 시안 저장. 범위는 `brief["parts"]`(지시서가 있으면) 아니면 `scope`. 범위가 `[]`면 `outside` `[]`. 비교 대상: `fromDraft`면 그 시안의 모션(`read_draft`의 두 번째 값), 아니면 베이스 모션, 둘 다 없으면 범위 밖 변경 없음. `why`는 편집 층 `reasons`의 그 부위 줄, 없으면 `""`.
  - 되돌리기: 시안을 읽고 `compare`로 이전 것(시안의 편집 층과 모션, 또는 베이스)을 찾고, `revert_part` → `clean_edit` → (시안의 지시서가 있으면) `apply_brief` → `build` → 경고 → 범위 밖 변경을 같은 비교 대상으로 다시 계산 → 새 시안 저장. 새 시안의 `compare`·`brief`·`scope`·`base`·`style`은 원래 시안 것.
- [ ] **Step 4: Run to pass** — `.venv/bin/python -m pytest tests/test_motion_create_server.py tests/test_studio_server.py -q` PASS
- [ ] **Step 5: Commit** — `"Studio server: a brief job before the make, a make held to its brief, the parts changed outside it shown and each put back"`

---

### Task 7: 화면 — 고칠 범위, 지시서 카드, 범위 밖 변경

**Files:**
- Modify: `catalog/viewer.html` (마크업·스타일), `catalog/studio/create.js`
- Test: `tests/viewer_create_logic.js`(시나리오 추가), `tests/test_motion_create_page.py`

**Interfaces:**
- Consumes: Task 6의 HTTP. 부위 id·이름은 Global Constraints.
- Produces (create.js 함수, node 시험이 부름):
  - `createScope()` → `{mode, parts}`(칩 상태; 베이스 없으면 `{mode: "all", parts: []}`)
  - `briefBody({request, style, base, images, scope, continuing})` → `/api/motion-brief` 본문
  - `createBody({..., brief, scope})` — 지금 함수에 두 칸(있을 때만)
  - `briefCardHtml(brief, face, aiBrief)` → 카드 HTML(디자이너가 바꾼 칸에 `changed` 클래스, 글은 모두 `esc`)
  - `toBrief(px, face, kind)` → 그린 상자(효과: `[x0, y0, x1, y1]` 캔버스 px) 또는 원의 가운데(기호: `[x, y]`)를 `{anchor, box}` 또는 `{anchor, at}`로; `fromBrief(graphic, face)` → 캔버스 px로
  - `outsideHtml(draft)` → 범위 밖 변경 목록 HTML(항목마다 `data-revert="<part>"` 버튼)

- [ ] **Step 1: Write the failing tests** — node 시나리오와 pytest:

```python
def test_the_scope_chips_go_with_the_brief_and_the_make():
    out = run("scope")
    assert out["none"] == {"mode": "all", "parts": []}                    # (no base: no chips)
    assert out["parts"] == {"mode": "parts", "parts": ["mouth", "graphic"]}
    assert out["briefBody"]["scope"] == out["parts"] and out["makeBody"]["scope"] == out["parts"]

def test_the_brief_card_marks_what_the_designer_changed_and_escapes_the_ai_words():
    out = run("brief-card")
    assert out["html"].count('class="changed') == 1 and "&lt;img" in out["evil"] and "<img src=x" not in out["evil"]

def test_a_brief_made_is_sent_as_the_designer_left_it():
    out = run("brief-make")  # brief job done -> card -> one size changed -> 이대로 만들기
    assert out["posts"][-1]["brief"]["graphics"][0]["size"] == "head"

def test_outside_changes_list_with_a_revert_each():
    out = run("outside")
    assert 'data-revert="eyes"' in out["html"] and "눈" in out["html"] and out["reverted"] == {"draftId": "d1", "part": "eyes"}

def test_an_area_drawn_on_the_preview_is_kept_from_the_nearest_anchor_in_r():
    out = run("area")
    # a box drawn above the head of a face with r 30 and top at [230, 110]: anchor "top", box in r, and back
    assert out["graphic"]["anchor"] == "top" and out["graphic"]["box"] == pytest.approx([-1, -3, 1, 0], abs=0.01)
    assert out["back"] == pytest.approx(out["drawn"], abs=0.3)  # (px)
    assert out["mark"]["anchor"] == "spot" and out["shown"] == ["flame", "note"]  # (fresh only)

def test_going_on_from_a_draft_opens_its_brief():
    out = run("continue-brief")
    assert out["posts"][-1]["fromDraft"] == "d1" and out["card"]  # (the brief job asked with the draft)
```

- [ ] **Step 2: Run to fail** — `.venv/bin/python -m pytest tests/test_motion_create_page.py -q` → FAIL
- [ ] **Step 3: Implement**
  - 왼쪽 칸: 베이스 아래 「고칠 범위」(`전체 다시` / `일부만` + 칩 `FIXED`의 8개와 `기호`·`새 그림`), 베이스가 없으면 숨김. 「만들기」 자리에 주 버튼 「지시서 만들기」, 그 옆 보조 「바로 만들기」(지금의 만들기).
  - 지시서 작업이 끝나면 카드는 왼쪽 칸(요청 아래)에, 가운데 프리뷰는 쉬는 자세로 멈추고 편집 상태가 된다(`#frame` 위에 같은 크기의 SVG 겹침, 화면 px ↔ 캔버스 px는 겹침의 크기와 `face.canvas`로).
    - `fresh`의 효과마다 영역 점선 상자와 이름표: 끌어 옮기기, 모서리 당기기, 카드에서 그 그림을 고른 채 빈 곳을 끌면 새로 그리기. 기호마다 기호 크기의 원 표시: 끌어 옮기기. 카드에서 고른 그림의 표시가 강조된다.
    - 저장 형식 바꾸기(화면에서): 그린 상자의 가운데에서 가장 가까운 `face.anchors`의 기준점을 `anchor`로, 상자를 그 기준점에서 `face.r`로 나눈 r 단위 `box`로. 기호는 원의 가운데로 `anchor`·`at`. 이 함수 `toBrief(px, face)`·`fromBrief(graphic, face)`는 node 시험이 부른다(왕복이 0.01r 안에서 같아야 함).
    - `fresh`에 없는 그림(이전 시안·베이스에 있던 것)은 표시하지 않는다.
    - 카드의 종류 바꾸기는 `default_graphic`과 같은 시작값(서버의 값을 화면에 같은 숫자로 둔다: `size_target` 값은 `face` 결과에 `sizes: {half, mark, double, head}`(r)로 함께 받는다 — Task 6의 `face`에 이 칸을 더한다).
    - 타이밍은 막대 양 끝을 끌어 프레임을 바꾼다(키보드: 막대에 초점이 있으면 ←/→로 1프레임). 「+ 새 그림」(이름·설명을 묻고 기본값 `forehead`·`mark`·`stay`·1·전체 구간)과 그림마다 「이 그림 빼기」. 「다시 해석」, 「지시서 없이 바로 만들기」, 「이대로 만들기」.
  - 지시서 작업 진행·실패는 만들기와 같은 진행 칸.
  - 이력의 시안 줄: 지시서가 있으면 태그 「지시서」, `outside`가 있으면 「범위 밖 변경 N」 목록(부위 이름, 이유, 「되돌리기」). 되돌리기는 `/api/motion-create/revert` → 새 시안을 이력에 더하고 보인다.
  - 「이어서 고치기」(글): 칩이 뜨고, 「지시서 만들기」가 `fromDraft`로 지시서를 묻는다(카드는 이전 지시서를 바탕으로 AI가 고친 것).
- [ ] **Step 4: Run to pass** — `.venv/bin/python -m pytest tests/test_motion_create_page.py tests/test_viewer.py -q -k "create or motion"` PASS
- [ ] **Step 5: Commit** — `"Motion maker page: pick the parts to change, correct Claude's brief on a card and draw new effects' areas on the preview before making, and put back what changed outside them"`

---

### Task 8: 문서와 실제 확인

**Files:**
- Modify: `docs/motion-creator.md` (새 절 「지시서」: 흐름, 카드, 서버가 맞추는 것, 범위 밖 변경과 되돌리기, 엔드포인트 표 두 줄, 시험 목록), `CLAUDE.md`의 「모션 만들기」 자주 틀린 규칙에 세 줄
- Test: 없음(문서). 전체 시험.

- [ ] **Step 1: `CLAUDE.md`에 더할 줄**
  - 부위 판정은 `motion_parts.part_of_track` 한 곳이다. 새 기호·효과·몸짓·뼈를 더하면 그 트랙이 올바른 부위로 가는지 `tests/test_motion_parts.py`가 본다.
  - 지시서에 맞추는 것(길이·기준점·크기·타이밍)은 서버가 한다(`motion_brief.prepare`·`apply_brief`). 움직임·개수·그림이 아닌 타이밍은 경고만.
  - 범위 밖 변경은 되돌리지 않고 보인다. 되돌리기는 AI 없이 편집 층에서(`motion_parts.revert_part`).
- [ ] **Step 2: 실제 확인(시험용 가짜 연결)** — `MOTION_AI=fake ./studio.sh` 대신 서버 시험이 덮지 않는 것만: `.venv/bin/python -m pytest tests/ -q` 전체 PASS를 확인한다. 화면 확인은 사용자 몫이다(스크린샷 확인 안 함).
- [ ] **Step 3: 지시서 호출 비용·시간**: 실제 API로는 재지 않는다(돈이 든다). 문서에 「실제 값은 사용자가 처음 써 볼 때 설정 화면의 쓴 금액으로 확인」이라고 적는다.
- [ ] **Step 4: Commit** — `"Docs: the motion maker's brief, the parts it holds the make to and the changes put back"`
