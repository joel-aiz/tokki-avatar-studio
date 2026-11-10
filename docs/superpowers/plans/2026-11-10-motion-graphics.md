# 모션 만들기 2단계(AI가 그리는 새 그림) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 디자이너의 요청(글·레퍼런스 이미지)에 기존 재료로 안 되는 그림(예: 머리 위로 솟구치는 불꽃)이 필요하면, AI가 기존 기호의 스타일로 새 그림을 데이터로 그려 모션에 넣고, 스튜디오가 검사·정리해 어느 아바타에도 같은 자리·비율로 그린다. 하루 비용 상한은 없앤다.

**Architecture:** 편집 층에 `graphics`(그림 → 조각 → 도형·키)를 더한다. 새 모듈 `pipeline/motion_graphics.py`가 정리(팔레트·상한·보임 규칙·캔버스), 트랙 만들기, SVG 다시 쓰기를 맡는다. `Motion`은 그림의 모양(`graphics`)만 들고, 움직임은 조각마다 뼈·투명도 트랙(`g_<그림>_<번호>`)으로 들고 다닌다. 얼굴 아이템의 모션 조각을 구울 때와 미리보기를 합칠 때 같은 함수(`with_graphics`)가 리그 사본에 조각 파트·뼈를 더하므로, 그 뒤(내보내기·합치기·JS 재생·로티)는 지금 코드 그대로 돈다.

**Tech Stack:** Python 3, numpy, `anthropic` SDK(스트리밍), 바닐라 JS(`catalog/studio/*.js`), pytest, node(페이지 로직 시험).

**Spec:** `docs/superpowers/specs/2026-11-10-motion-graphics-design.md`

## Global Constraints

- AI가 준 글은 SVG·HTML에 그대로 들어가지 않는다. 도형은 숫자·팔레트 색으로 해석한 뒤 `motion_graphics`가 SVG를 다시 쓴다. 화면에는 서버가 다시 쓴 SVG만 `<img src="data:image/svg+xml,...">`로 보인다.
- 플랫 규칙: 도형은 면(fill) 또는 선(stroke) 하나만. 둘 다 있으면 면을 남기고 선을 뺀다. 흰색(`#FFFFFF`)은 면으로만 쓴다. 그라데이션·필터·외부 참조는 형식상 들어올 수 없다.
- 팔레트는 `pipeline/generated.py`의 기호·효과 색 상수만이다(아바타 피부·머리 색 없음). 도형 투명도 0.3~1.
- 기준점 다섯: `spot`(기호 자리), `forehead`, `top`(머리 꼭대기), `cheek_L`, `cheek_R`. 앞의 셋은 `head`, 볼은 `features` 뼈를 따른다. 크기·좌표는 눈 반지름(r) 단위, y는 아래가 +.
- **움직임 거리는 대표 얼굴의 r로 픽셀로 바꾼다.** 모션 트랙은 아이템과 상관없이 하나라서다(기존 기호의 움직임도 픽셀이다). 모양과 쉬는 자리는 얼굴마다 그 얼굴의 r로 그린다.
- 0프레임과 마지막 프레임에 새 그림은 보임 0. 보임이 0↔100으로 바뀌는 데는 기존 기호의 가장 빠른 등장만큼(`SHOW_FRAMES`) 걸린다.
- 캔버스 545×763은 바꾸지 않는다. 대표 얼굴에서 밖으로 나가면 그림을 기준점 쪽으로 줄여 들이고 적는다.
- 1단계 원칙: 맞출 수 있는 것은 고치고 「고친 곳」에 적는다. 거절(ValueError, 한국어)은 모르는 이름·틀린 형식(허용하지 않은 경로 명령 포함)뿐이다. 경고는 보이기만 한다.
- 그림 없는 모션은 지금과 한 글자도 같은 결과다: `motion_hash`, 조각, 점검, `engine/scripts/fixtures.sh` 기준 파일, 로티.
- 시험은 네트워크 없이(`MOTION_AI=fake`, 가짜 클라이언트). 디자이너 모션 폴더는 시험에서 빈 폴더(`AVATAR_USER_MOTIONS_DIR`).
- 하루 상한 없음: API 방식은 오늘 쓴 금액과 상관없이 부른다. 쓴 금액 기록(`build/motion_ai_usage.jsonl`)과 화면의 「오늘 쓴 금액·누적」은 남긴다.
- 최대 토큰 기본 32,000, 범위 1,000~128,000. API 호출은 스트리밍(`client.beta.messages.stream(...)` → `get_final_message()`).
- 화면 글·오류 문구는 한국어. 커밋 제목은 바뀐 동작을 영어 문장으로, 끝에 저장소 규칙의 Co-Authored-By·Claude-Session 줄.
- 테스트 명령: `../../../.venv/bin/python -m pytest tests/<file> -v`(워크트리에 `.venv`가 없음).

## Review Focus

1. **캐시된 리그를 건드림**: `live_compose`는 `rigs`를 호출 사이에 남긴다. `with_graphics`가 원래 리그의 `parts`·`bones`를 고치면 다음 미리보기(다른 모션)에 지난 그림이 남는다. 사본만 고친다(Task 5 `test_with_graphics_leaves_the_rig_as_it_was`).
2. **같은 이름의 그림이 베이스와 편집 층에 둘 다 있음**: 저장한 모션을 베이스로 고르고 AI가 같은 이름을 다시 쓰면 트랙이 합쳐져 모양이 섞인다. 편집 층 쪽 이름을 바꾸고 적는다(Task 4 `test_a_graphic_named_as_the_base_s_is_renamed_and_said`).
3. **변환을 거치며 `graphics`가 사라짐**: `joint_rules.conform`, `motions.with_held`, `motion_types.variant`, `accessories.with_tail_sway`가 새 `Motion`을 만들면 그림이 빠져 미리보기·저장 뒤 재생에서 안 보인다(Task 2 `test_graphics_survive_every_motion_transform`).
4. **옛 모션 파일·시안**: 1단계에서 저장한 모션·내보낸 파일·남아 있는 시안에는 `graphics`가 없다. 그대로 읽히고 해시가 같아야 한다(Task 2 `test_a_motion_without_graphics_reads_and_hashes_as_before`).
5. **가져온 파일의 그림**: 손으로 고친 내보내기 파일에 허용하지 않은 도형·색이 들어 있으면 거절한다(돈이 든 답이 아니라 고치지 않음). SVG는 어차피 다시 쓰지만 잘못된 데이터를 저장하지 않는다(Task 7 `test_an_imported_motion_with_a_bad_graphic_is_refused`).

---

### Task 1: API 호출 — 하루 상한 없음, 스트리밍, 최대 토큰 32,000

**Files:**
- Modify: `pipeline/local_settings.py`(`DAILY_USD`, `daily_usd()` 삭제, `ai_settings()`에서 `dailyUsd` 삭제, `MAX_TOKENS = 32000`, `MAX_TOKENS_RANGE = (1000, 128000)`, 머리 설명)
- Modify: `pipeline/motion_ai.py`(`generate`의 상한 검사 삭제, `_ask_api`를 스트리밍으로, 머리 설명)
- Modify: `tools/studio_server.py`(`SETTING_NAMES`의 `dailyUsd`, `DAILY_USD_MAX`, `clean_ai_settings`의 상한 검사 삭제, 머리 설명의 엔드포인트 목록)
- Modify: `catalog/studio/settings.js`, `catalog/studio/index.html`(「하루 상한」 칸 삭제. 「오늘 쓴 금액: 약 $x · 누적 $y」만)
- Test: `tests/test_local_settings.py`, `tests/test_motion_ai.py`, `tests/test_motion_create_server.py`

**Interfaces:**
- Produces: `local_settings.ai_settings()` → `{mode, keySet, keyTail, claudeFound, model, effort, maxTokens, spentTodayUsd, spentTotalUsd}`(dailyUsd 없음). `POST /api/motion-ai/settings`에 `dailyUsd`가 오면 「모르는 설정」 400.

- [ ] **Step 1: 실패하는 시험.** 하루 상한 시험(`test_the_daily_limit_stops_before_calling` 등)을 지우고 다음을 더한다.

```python
def test_the_api_is_asked_whatever_was_spent_today(monkeypatch, fake_client):
    monkeypatch.setattr(motion_ai, "spent_today", lambda: 1e6)
    got = motion_ai.generate("웃기", None, None)        # (MOTION_AI=api, 가짜 클라이언트)
    assert fake_client.streamed == 1 and got["mode"] == "api"

def test_the_answer_is_streamed_with_32000_tokens_by_default(fake_client):
    motion_ai.generate("웃기", None, None)
    assert fake_client.kwargs["max_tokens"] == 32000
    assert fake_client.kwargs["output_config"]["format"]["schema"] == motion_edit.EDIT_SCHEMA

def test_max_tokens_takes_up_to_128000(monkeypatch):
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "128000"); assert local_settings.max_tokens() == 128000
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "128001"); assert local_settings.max_tokens() == 32000

def test_settings_have_no_daily_limit():
    assert "dailyUsd" not in local_settings.ai_settings()
    with pytest.raises(ValueError, match="모르는 설정"):
        studio_server.clean_ai_settings({"dailyUsd": 5})
```
가짜 클라이언트(`fake_client` 픽스처, 기존 가짜를 고침)는 `beta.messages.stream(**kwargs)`가 컨텍스트 매니저를 돌려주고 그 `get_final_message()`가 지금 가짜 응답과 같은 객체를 준다. `streamed`·`kwargs`를 남긴다. 거절·`max_tokens`로 잘림·인증 오류 시험은 스트리밍 가짜로 그대로 통과해야 한다.
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_ai.py tests/test_local_settings.py tests/test_motion_create_server.py -v` → 새 시험 FAIL
- [ ] **Step 3:** 구현. `_ask_api`: `with _client().beta.messages.stream(model=..., max_tokens=..., system=..., messages=..., output_config=..., betas=[FALLBACK_BETA], fallbacks="default") as s: r = s.get_final_message()`. `anthropic.AnthropicError`를 잡는 `try`가 `with` 전체를 감싼다. 이후(사용량·거절·잘림·텍스트)는 그대로. `settings.js`의 하루 상한 검사·보내기 삭제.
- [ ] **Step 4:** 같은 명령 → PASS. `node tests/viewer_create_logic.js`가 있다면 함께.
- [ ] **Step 5:** 커밋 `Motion maker: the API is asked whatever was spent today, and its answer streams with up to 32,000 tokens by default`

### Task 2: `Motion.graphics` — 저장·해시·변환을 지나며 남음

**Files:**
- Modify: `pipeline/rig_model.py`(`Motion`에 `graphics: list = None`)
- Modify: `pipeline/motion_data.py`(`graphics` 왕복: 없으면 키를 쓰지 않고, 읽을 때 없으면 None)
- Modify: `pipeline/fragments.py`(`motion_hash`: `motion.graphics`가 있을 때만 `data["graphics"]`를 넣음)
- Modify(필요한 곳만): `pipeline/joint_rules.py`(`conform`), `pipeline/motions.py`(`with_held`), `pipeline/motion_types.py`(`variant`), `pipeline/accessories.py`(`with_tail_sway`) — 새 `Motion`을 만들면 `graphics`를 넘긴다
- Test: `tests/test_motion_data.py`

**Interfaces:**
- Produces: `Motion.graphics: list[dict] | None` — 정리된 그림의 모양만: `[{"name": str, "anchor": str, "pieces": [{"pivot": [x, y], "shapes": [shape]}]}]`(shape는 Task 3의 정리된 형식). 트랙은 일반 트랙: 뼈 `g_<name>_<i>`(translate px·rotate·scale), 투명도 `g_<name>_<i>`.

- [ ] **Step 1: 실패하는 시험.**

```python
G = [{"name": "flame", "anchor": "top", "pieces": [{"pivot": [0.0, 0.0], "shapes": [
    {"type": "circle", "cx": 0.0, "cy": -1.0, "r": 0.8, "fill": "#F2463A", "opacity": 1.0}]}]}]

def test_a_motion_without_graphics_reads_and_hashes_as_before():
    m = motions.smile()
    d = motion_data.motion_to_data(m)
    assert "graphics" not in d
    assert fragments.motion_hash(motion_data.motion_from_data(d)) == fragments.motion_hash(m)
    d.pop("graphics", None); assert motion_data.motion_from_data(d).graphics is None

def test_graphics_go_to_json_and_back_and_change_the_hash():
    m = motions.smile(); h = fragments.motion_hash(m)
    m.graphics = copy.deepcopy(G)
    back = motion_data.motion_from_data(json.loads(json.dumps(motion_data.motion_to_data(m))))
    assert back.graphics == G and fragments.motion_hash(back) != h

def test_graphics_survive_every_motion_transform():
    m = motions.wave(); m.graphics = copy.deepcopy(G)
    for out in (joint_rules.conform(m), motions.with_held(m), accessories.with_tail_sway(m),
                *(motion_types.variant(m, t) for t in motion_types.TYPES)):
        assert out.graphics == G
```
(`motion_types.TYPES`가 다른 이름이면 그 모듈의 타입 목록을 쓴다.)
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_data.py -v` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS. `../../../.venv/bin/python -m pytest tests/test_fragments.py tests/test_store.py -q`도 PASS(해시 그대로).
- [ ] **Step 5:** 커밋 `Motion data: a motion can carry its own graphics, kept through every transform and in its hash, while one without them stays as it was`

### Task 3: 기준점과 대표 얼굴 기록

**Files:**
- Modify: `pipeline/auto_rig.py`(기호를 만드는 곳, 1171~1203줄 부근: `geo["marks"]`를 남김. 파트·뼈는 바꾸지 않음)
- Create: `tools/motion_graphics_reference.py`(대표 얼굴을 리깅해 `catalog/motion_graphics_reference.json`을 씀)
- Create: `catalog/motion_graphics_reference.json`
- Create: `pipeline/motion_graphics.py`(이 태스크에서는 `ANCHORS`, `reference()`만)
- Test: `tests/test_motion_graphics.py`

**Interfaces:**
- Produces:
  - `rig.geometry["marks"] = {"r": float, "spot": [x, y], "forehead": [x, y], "top": [x, y], "cheek_L": [x, y], "cheek_R": [x, y]}`(캔버스 px).
  - 처음 계산식: `spot`은 지금 기호 자리 그대로, `top`은 지금 `orbit`, `forehead`는 두 눈 중심의 가운데에서 위로 2.6r, `cheek_L/R`은 `generated.cheek_centers(eye)`를 캔버스 좌표로(L이 화면 왼쪽). 스튜디오에서 본 뒤 조정한다.
  - `motion_graphics.ANCHORS = {"spot": "head", "forehead": "head", "top": "head", "cheek_L": "features", "cheek_R": "features"}`(기준점 → 부모 뼈).
  - `motion_graphics.reference() -> dict`(캐시): 파일 내용. `{"face": "faceexpression001-01", "canvas": [545, 763], "r", "anchors": {...px}, "eyes": [[cx, cy, rad], ...], "mouth": [x0, y0, x1, y1], "marks": {기호 이름: {"anchor": "spot", "shapes": [shape...]}}, "markMax": r 단위의 가장 큰 기호 크기(외접 상자 대각선), "strokes": [가장 가는, 가장 굵은 선 굵기(r)], "speed": 기존 기호 뼈의 가장 빠른 이동(r/프레임)}`. `marks`는 `anger, exclaim, question, sorry_drop, thought, bulb, twinkle_a, swirl, zzz, star_a`를 그 기호 자리 기준 r 단위 도형(Task 3의 shape 형식, 경로는 절대 `M/L/C/Z`, 소수 둘째 자리)으로.

- [ ] **Step 1: 실패하는 시험.**

```python
FACES = [("faceexpression", f"faceexpression00{i}-01") for i in (1, 2, 3, 4)]

@pytest.mark.parametrize("src", FACES)
def test_the_anchors_sit_alike_on_every_face(item_rigs, src):
    _, rig, _, _ = item_rigs(*src)
    g = rig.geometry["marks"]; r = g["r"]
    at = lambda k: np.array(g[k]) / r
    assert at("top")[1] < at("forehead")[1] < at("cheek_L")[1]
    assert at("cheek_L")[0] < at("forehead")[0] < at("cheek_R")[0]
    assert abs(at("cheek_L")[1] - at("cheek_R")[1]) < 0.2

def test_the_rig_s_parts_and_bones_are_as_before(item_rigs):
    _, rig, _, _ = item_rigs(*FACES[0])
    assert not any(p["name"].startswith("g_") for p in rig.parts) and not any(b.startswith("g_") for b in rig.bones)

def test_the_reference_file_is_what_the_tool_measures_now(item_rigs):
    from tools.motion_graphics_reference import measure   # (도구의 함수: 파일을 쓰지 않고 내용을 돌려줌)
    assert measure(item_rigs) == motion_graphics.reference()
```
(`measure`의 인자는 도구가 리그를 얻는 방법에 맞춘다. 시험 픽스처 `item_rigs(slot, item)`를 받을 수 있게.)
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_graphics.py -v` → FAIL
- [ ] **Step 3:** 구현하고 `../../../.venv/bin/python tools/motion_graphics_reference.py`로 파일을 쓴다.
- [ ] **Step 4:** 같은 명령 → PASS. `tests/test_face3.py tests/test_fragments.py tests/test_equivalence.py -q` PASS.
- [ ] **Step 5:** 커밋 `Rigging: a face keeps where its marks, forehead, head top and cheeks are, and the reference face's marks are written down in eye radii`

### Task 4: 그림 정리 — `clean_graphics`

**Files:**
- Modify: `pipeline/motion_graphics.py`
- Test: `tests/test_motion_graphics.py`

**Interfaces:**
- Consumes: Task 3의 `ANCHORS`, `reference()`; `motion_edit.EASES`.
- Produces:
  - 상수(처음 값): `MAX_GRAPHICS = 4`, `MAX_PIECES = 8`(그림마다), `MAX_SHAPES = 6`(조각마다), `MAX_COMMANDS = 40`(경로마다), `MAX_KEYS = 16`(조각마다), `COORD = 8.0`(도형 좌표·pivot의 |값| r), `MOVE = 12.0`(키 x·y의 |값| r), `SCALE = (0, 300)`, `ROTATE = (-720, 720)`, `WIDTH = (0.1, 1.0)`(선 굵기 r), `OPACITY = (0.3, 1.0)`, `NAME = re.compile(r"[a-z][a-z0-9]{0,15}")`.
  - `PALETTE: dict[str, str]` — `generated.py`의 `MARK_RED, MARK_BLUE, MARK_PURPLE, MARK_GLOOM, STAR_YELLOW, BULB_YELLOW, BULB_BASE, HEART_PINK, FLUSH_PINK, SWEAT_FILL, TEAR_FILL, SIGH_EDGE, SWIRL_WHITE, CONFETTI_COLORS`와 생각 풍선 점의 `#000000`. 이름은 상수 이름 소문자(`mark_red`…, `confetti_1`…).
  - `SHOW_FRAMES: int` — 기존 기호(`rig_pose.MARK_CLIPS`) 중 보임 0에서 가장 많이 보일 때까지 가장 빨리 가는 프레임 수(최소 2). 모듈을 읽을 때 한 번 잰다.
  - 순환 import를 막기 위해 `motion_edit.EASES`를 `rig_model.EASES`로 옮기고 `motion_edit`·`motion_graphics` 둘 다 거기서 가져온다(`motion_edit.EASES` 이름은 남김). `motion_graphics`는 `motion_edit`을 import하지 않는다.
  - `GRAPHICS_SCHEMA: dict` — 편집 층의 `graphics` 필드 JSON 스키마(배열). 그림 `{name, anchor(enum ANCHORS), pieces}`, 조각 `{pivot: [x, y], shapes, keys}`, 도형 `{type: enum path|circle|ellipse, d?, cx?, cy?, r?, rx?, ry?, fill?, stroke?, width?, opacity?}`(색은 `#RRGGBB` 글), 키 `{frame, x?, y?, rotate?, scale?, show, ease?}`.
  - `clean_graphics(items: list, frames: int, fixes: list, taken: set = frozenset()) -> list[dict]` — 정리된 그림(키 포함). 이름이 `taken`(베이스의 그림 이름)에 있으면 뒤에 `2`, `3`…을 붙이고 적는다. 형식 오류는 ValueError.
  - `defs(graphics) -> list[dict]` — 키를 뺀 모양(`Motion.graphics`의 형식).
  - `check_defs(defs) -> list[dict]` — 가져오기용: 정리해서 바뀌는 것이 하나라도 있으면 ValueError(무엇이 문제인지 한국어로).

정리 규칙(이 순서로):
1. 이름: `NAME`에 안 맞으면 형식 오류. 같은 이름 둘이면 뒤의 것에 번호를 붙이고 적음. 상한을 넘는 그림·조각·도형·키는 뒤의 것을 빼고 적음.
2. 경로 `d`: 명령 `M L H V C Q Z`(대·소문자)만. 다른 명령(`A S T` 등)이나 숫자 아닌 것은 형식 오류(명령 이름을 적음). 절대 좌표 `M L C Q Z`로 바꿔 다시 쓴다(소수 둘째 자리). 명령이 `MAX_COMMANDS`를 넘으면 뒤를 자르고 적음. 원·타원은 숫자 필드로 받는다.
3. 좌표·pivot은 `±COORD`, 키 x·y는 `±MOVE`, scale·rotate·width·opacity는 각 범위로 자르고 적음.
4. 색: `#RRGGBB`가 아니면 형식 오류. 팔레트에 없으면 RGB 거리가 가장 가까운 팔레트 색으로 바꾸고 적음. 면과 선이 다 있으면 선을 빼고 적음. 흰 선은 `SIGH_EDGE`로 바꾸고 적음. 면도 선도 없으면 그 도형을 빼고 적음.
5. 키: 프레임은 0..frames로 자르고 같은 프레임은 뒤의 것(1단계 `_keyed`와 같음). 0프레임·마지막 프레임 키가 없으면 가장 가까운 키의 자세에 보임 0으로 더하고, 있으면 보임을 0으로(적음). 이웃한 두 키의 보임 차이가 50 이상인데 간격이 `SHOW_FRAMES`보다 짧으면, 보임이 낮은 쪽 키를 바깥으로(등장이면 앞으로, 퇴장이면 뒤로) 옮겨 간격을 맞춘다. 옮길 자리가 0..frames 밖이거나 다른 키가 있으면 반대쪽 키를 옮긴다. 적음.
6. 캔버스: 대표 얼굴(`reference()`)에서 모든 프레임의 조각 외접 상자(도형 상자를 그 프레임의 이동·회전·크기로 옮긴 네 모서리)가 545×763 밖으로 나가면, 그림 전체(도형 좌표·pivot·키 x·y)를 기준점을 중심으로 안에 드는 가장 큰 배율(0.05 단위로 내림)로 줄이고 적는다.

- [ ] **Step 1: 실패하는 시험.** (`flame()`은 기준점 `top`, 조각 2개 — 원 하나의 몸통, 경로 하나의 불똥 — 의 그림을 돌려주는 시험용 함수)

```python
def test_a_clean_flame_passes_unchanged():
    fixes = []; out = motion_graphics.clean_graphics([flame()], 60, fixes)
    assert fixes == [] and out[0]["name"] == "flame" and len(out[0]["pieces"]) == 2

def test_an_off_palette_color_snaps_to_the_nearest_and_is_said():
    g = flame(); g["pieces"][0]["shapes"][0]["fill"] = "#FF0000"
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert out[0]["pieces"][0]["shapes"][0]["fill"] == motion_graphics.PALETTE["mark_red"] and "#FF0000" in fixes[0]

def test_a_filled_and_stroked_shape_keeps_its_fill_only():
    ...  # fill + stroke → stroke·width 없음, fixes 1개

def test_an_arc_is_refused_naming_it():
    g = flame(); g["pieces"][1]["shapes"][0]["d"] = "M0 0A1 1 0 0 1 2 2"
    with pytest.raises(ValueError, match="A"):
        motion_graphics.clean_graphics([g], 60, [])

def test_relative_commands_are_rewritten_absolute():
    g = flame(); g["pieces"][1]["shapes"][0]["d"] = "m1 1l1 0h1v1z"
    out = motion_graphics.clean_graphics([g], 60, [])
    assert out[0]["pieces"][1]["shapes"][0]["d"] == "M1.00 1.00L2.00 1.00L3.00 1.00L3.00 2.00Z"

def test_the_ends_are_hidden_and_a_one_frame_pop_is_spread():
    g = flame(); g["pieces"][0]["keys"] = [{"frame": 0, "show": 100}, {"frame": 1, "show": 100},
                                           {"frame": 30, "show": 100}, {"frame": 31, "show": 0}]
    fixes = []; keys = motion_graphics.clean_graphics([g], 40, fixes)[0]["pieces"][0]["keys"]
    n = motion_graphics.SHOW_FRAMES
    assert [(k["frame"], k["show"]) for k in keys] == [(0, 0), (n, 100), (30, 100), (30 + n, 0), (40, 0)]
    assert fixes

def test_a_graphic_past_the_canvas_is_shrunk_toward_its_anchor():
    g = flame(); g["pieces"][0]["keys"][1]["y"] = -11.0   # 머리 위 11r: 대표 얼굴에서 캔버스 위로 나감
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert any("줄" in f for f in fixes)
    assert motion_graphics.inside_canvas(out[0], 60)        # (정리 6의 검사 함수를 공개로)

def test_over_cap_pieces_are_cut_and_said():
    g = flame(); g["pieces"] = g["pieces"] * 5               # 10개
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert len(out[0]["pieces"]) == motion_graphics.MAX_PIECES and fixes

def test_a_graphic_named_as_the_base_s_is_renamed_and_said():
    fixes = []; out = motion_graphics.clean_graphics([flame()], 60, fixes, taken={"flame"})
    assert out[0]["name"] == "flame2" and fixes

def test_check_defs_refuses_what_cleaning_would_change():
    d = motion_graphics.defs(motion_graphics.clean_graphics([flame()], 60, []))
    assert motion_graphics.check_defs(d) == d
    d[0]["pieces"][0]["shapes"][0]["fill"] = "#123456"
    with pytest.raises(ValueError): motion_graphics.check_defs(d)
```
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_graphics.py -v` → 새 시험 FAIL
- [ ] **Step 3:** 구현. `inside_canvas(graphic, frames) -> bool`도 공개.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion graphics: an AI's drawing is checked into flat shapes of the marks' colors, within caps and the canvas, hidden at both ends and never popping in one frame`

### Task 5: 편집 층의 `graphics` — 정리·조립·베이스에서 넘겨받기

**Files:**
- Modify: `pipeline/motion_edit.py`(`_schema`에 `"graphics": motion_graphics.GRAPHICS_SCHEMA`, `clean_edit`, `build`, `_merge`, `_drop_names`)
- Modify: `pipeline/motion_graphics.py`(`graphic_tracks`)
- Modify: `pipeline/motion_ai.py`(`base_summary`에 베이스의 그림 줄)
- Test: `tests/test_motion_edit.py`, `tests/test_motion_ai.py`

**Interfaces:**
- Consumes: Task 4의 `clean_graphics`, `defs`; Task 2의 `Motion.graphics`.
- Produces:
  - `motion_graphics.part_name(graphic: str, i: int) -> str` = `f"g_{graphic}_{i}"`.
  - `motion_graphics.graphic_tracks(graphics, frames) -> (bones: dict[str, BoneMotion], opacity: dict[str, Track])` — 키를 이징대로 프레임마다 펼친 트랙. translate는 `(x, y) × reference()["r"]` px, rotate는 도, scale은 `(s, s)` %, opacity는 보임 0..100.
  - `clean_edit`의 결과에 `"graphics": [...]`(정리된 그림, 키 포함). `taken`은 베이스의 그림 이름 중 drop하지 않은 것.
  - `build`: 편집 층의 트랙에 그림 트랙을 더하고 `m.graphics = 베이스의 남은 그림 defs + 편집 층의 defs`(없으면 None).
  - `drop`에 그림 이름(`flame`)이나 조각 이름(`g_flame_0`)을 적으면 그 그림 전체를 뺀다(조각 이름은 그림 이름으로 읽고 적음). `_merge`는 뺀 그림의 `g_<name>_*` 트랙을 버린다.
  - `base_summary`: 베이스에 그림이 있으면 `- graphic flame (top, 5 pieces): may go in "drop"` 줄들.

- [ ] **Step 1: 실패하는 시험.**

```python
def test_a_graphic_is_built_as_tracks_and_kept_on_the_motion():
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    m = motion_edit.build(edit, None, "u_t")
    assert m.graphics == motion_graphics.defs(edit["graphics"])
    assert "g_flame_0" in m.opacity and "g_flame_0" in m.bones
    assert m.opacity["g_flame_0"].value(0) == 0 and m.opacity["g_flame_0"].value(60) == 0

def test_a_base_s_graphics_are_kept_unless_dropped():
    base = motion_edit.build(motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)[0], None, "u_b")
    kept = motion_edit.build(motion_edit.clean_edit({"keys": []}, base)[0], base, "u_k")
    assert kept.graphics == base.graphics and "g_flame_0" in kept.opacity
    edit, fixes = motion_edit.clean_edit({"keys": [], "drop": ["g_flame_1"]}, base)
    gone = motion_edit.build(edit, base, "u_g")
    assert gone.graphics is None and "g_flame_0" not in gone.opacity and edit["drop"] == ["flame"] and fixes

def test_an_edit_without_graphics_builds_the_same_motion_as_before():
    for ex in motion_ai._examples():                       # (그림 없는 예시들)
        base = catalog_rig.all_motions().get(ex["base"]) if ex["base"] else None
        edit, _ = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
        m = motion_edit.build(edit, base, "u_x")
        assert m.graphics is None and edit["graphics"] == []

def test_the_base_summary_names_its_graphics():
    ...  # 위 base로 base_summary(base)에 "graphic flame (top, 2 pieces)"가 있음
```
(`from_rest(n)`은 쉬는 얼굴 키 두 개와 face_span만 있는 최소 편집 층을 돌려주는 시험용 함수.)
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_edit.py tests/test_motion_ai.py -v` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion maker: the edit layer can draw graphics, which play as their own tracks, and a saved motion's graphics carry over as a base unless dropped by name`

### Task 6: 그림을 그리기 — 굽기·미리보기·로티

**Files:**
- Modify: `pipeline/motion_graphics.py`(`piece_markup`, `with_graphics`, `preview_svg`)
- Modify: `pipeline/catalog_rig.py`(`rig_item`의 `bake`, `live_compose`의 `fragments`: 얼굴 슬롯(`FACE_SLOT`)이고 `motion.graphics`가 있으면 `with_graphics`를 거친 리그·owned로 `motion_layers`·`export_lottie`·`item_fragment`)
- Test: `tests/test_motion_graphics.py`, `tests/test_store.py`(필요하면)

**Interfaces:**
- Consumes: Task 3의 `geometry["marks"]`, `ANCHORS`; Task 5의 `part_name`.
- Produces:
  - `GRAPHIC_BAND = 1001`(기존 기호 1000보다 앞).
  - `piece_markup(piece, anchor_px, r) -> str` — 그 얼굴 좌표의 SVG 요소들. 모든 도형을 `<path d=... fill=... fill-opacity=...>` 또는 `stroke=... stroke-width=... stroke-opacity=... stroke-linecap="round" stroke-linejoin="round" fill="none"`로. 원·타원은 `generated._circle_d`·`_ellipse_d`로. 색은 팔레트 값만, 숫자는 `:.2f`.
  - `with_graphics(rig, owned, motion) -> (rig2, owned2)` — `rig`를 고치지 않은 사본에, 그림마다 조각을 파트로 더한다: 이름·뼈 `part_name`, 부모 `ANCHORS[anchor]`, 피벗 `anchor_px + pivot × r`, `hidden: True`, `role: "generated"`. SVG는 `build/motion_graphics/<내용 sha1 앞 16자>.svg`(전체 캔버스, `generated.write_part`와 같은 머리)에 쓴다. 파트는 `rig.parts` 끝에 붙인다(다른 파트의 순서 번호가 바뀌지 않게). 목록 뒤의 조각이 앞에 그려지도록 거꾸로 붙인다. `owned2[name] = ("effect", GRAPHIC_BAND)`.
  - `preview_svg(graphic_def, motion) -> str` — 화면의 「새 그림」 칸에 보일 독립 SVG(대표 얼굴의 r, 그림 둘레에 맞춘 viewBox, 조각마다 가장 많이 보이는 프레임의 이동·회전·크기 적용, 그 보임을 `opacity`로).

- [ ] **Step 1: 실패하는 시험.**

```python
def made(): # Task 5의 시험처럼 불꽃 그림을 가진 모션
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    return motion_edit.build(edit, None, "u_flame")

@pytest.mark.parametrize("src", FACES)
def test_a_graphic_sits_at_its_anchor_in_eye_radii_on_every_face(item_rigs, src):
    _, rig, _, owned = item_rigs(*src)
    rig2, owned2 = motion_graphics.with_graphics(rig, owned, made())
    g = rig.geometry["marks"]; bone = rig2.bones["g_flame_0"]
    assert bone.parent == "head" and owned2["g_flame_0"] == ("effect", motion_graphics.GRAPHIC_BAND)
    assert np.allclose((np.array(bone.pivot) - g["top"]) / g["r"], flame()["pieces"][0]["pivot"], atol=1e-6)
    # 모양도 r 비율: 도형 상자 크기 / r 이 얼굴마다 같음
    box = svg_box(rig2.parts[-1]["svg"])  # (시험용: SVG 경로 점의 외접 상자)
    assert np.allclose((box[2] - box[0]) / g["r"], expected_width_in_r(), atol=0.02)

def test_with_graphics_leaves_the_rig_as_it_was(item_rigs):
    _, rig, _, owned = item_rigs(*FACES[0])
    parts, bones = list(rig.parts), dict(rig.bones)
    motion_graphics.with_graphics(rig, owned, made())
    assert rig.parts == parts and rig.bones == bones

def test_the_graphic_svg_has_only_what_is_allowed(item_rigs):
    ...  # with_graphics가 쓴 SVG를 ElementTree로 읽어 svg·path 요소와 허용 속성(d, fill, fill-opacity, stroke,
         # stroke-width, stroke-opacity, stroke-linecap, stroke-linejoin)만 있고 색은 PALETTE 값뿐

def test_the_baked_fragment_and_the_live_preview_draw_the_same_graphic(catalog, head_box, tmp_store):
    ...  # 얼굴 아이템 하나를 rig_item으로 made()에 대해 굽고(fragment 파일), live_compose 쪽 fragments와 비교:
         # g_flame_* 레이어의 shapes·ks가 같다

def test_motions_without_graphics_bake_the_same_fragments(catalog, head_box, tmp_store):
    ...  # smile·angry를 이 태스크 전후의 코드로 구운 얼굴 조각이 같다(전의 결과는 Step 0에서 저장한 파일과 비교)
```
- [ ] **Step 0(먼저):** 고치기 전에 얼굴 아이템 둘(인상 1·3)의 smile·angry 조각을 구워 `build/` 밖 임시 폴더에 저장해 둔다(마지막 시험의 기준).
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_graphics.py -v` → FAIL
- [ ] **Step 3:** 구현. `composeMotion`(JS)과 로티 내보내기는 고치지 않는다: 그림 레이어가 모션 조각에 뼈 정의와 함께 들어 있으므로 지금 합치기로 보인다. 그렇지 않으면 원인을 찾아 고치고 `tests/test_viewer.py`의 엔진·파이프라인 그림 비교가 그대로인지 본다.
- [ ] **Step 4:** 같은 명령 → PASS. `tests/test_fragments.py tests/test_store.py tests/test_viewer.py -q` PASS.
- [ ] **Step 5:** 커밋 `Motion graphics: a motion's graphics are drawn into the face's fragment at every face's own anchors and eye size, in front of hats and glasses, alike when baked and in the preview`

### Task 7: 스타일 경고와 가져오기 검사

**Files:**
- Modify: `pipeline/motion_graphics.py`(`graphic_warnings`)
- Modify: `pipeline/motion_style.py`(`style_warnings`가 `m.graphics`가 있으면 그 경고를 더함)
- Modify: `pipeline/user_motions.py`(`import_`: 모션 데이터의 `graphics`를 `check_defs`로)
- Test: `tests/test_motion_graphics.py`, `tests/test_user_motions.py`

**Interfaces:**
- Produces: `graphic_warnings(m: Motion) -> list[str]`(한국어). 대표 얼굴(`reference()`) 기준:
  - 크게: 그림의 외접 상자 대각선(r)이 `markMax`의 1.5배를 넘음.
  - 얼굴을 덮음: 가장 많이 보이는 프레임의 조각 상자가 `eyes`의 원이나 `mouth` 상자와 겹침.
  - 빠르게: 조각 뼈의 프레임당 이동(r)이 `speed`의 1.5배를 넘음.
  - 선 굵기: `strokes` 범위 밖.
  - 겹침: 같은 모션의 기존 기호(마크 클립)와 같은 기준점에서 같은 프레임에 보임.

- [ ] **Step 1: 실패하는 시험.**

```python
def test_a_graphic_over_the_eyes_is_warned_not_changed():
    m = made_at("spot", pivot=[-3.0, 3.5])   # (기호 자리에서 오른쪽 눈 위로)
    before = copy.deepcopy(m.graphics)
    assert any("얼굴" in w for w in motion_style.style_warnings(m)) and m.graphics == before

def test_the_existing_motions_get_no_graphic_warnings():
    for make in motions.ALL:
        assert not motion_graphics.graphic_warnings(make())

def test_an_imported_motion_with_a_bad_graphic_is_refused(tmp_user_motions):
    data = exported_with_graphic(); data["motion"]["graphics"][0]["pieces"][0]["shapes"][0]["fill"] = "#123456"
    with pytest.raises(ValueError): user_motions.import_(data)
```
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_graphics.py tests/test_user_motions.py tests/test_motion_style.py -v` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion maker: a drawn graphic that is big, fast, over the face or overlapping a mark is warned, and an imported one that is not clean is refused`

### Task 8: AI에게 — 그림 그리는 법, 방식, 이어서 고치기

**Files:**
- Modify: `pipeline/motion_ai.py`(`SYSTEM_TEMPLATE`, `system_text`, `build_messages`, `generate`)
- Modify: `catalog/motion_create_examples.json`(불꽃 예시 하나: 화남 베이스 + "이마 위로 불꽃이 로켓처럼 위로 폭발", 그림 포함. 정리했을 때 고친 곳 0)
- Test: `tests/test_motion_ai.py`

**Interfaces:**
- Consumes: Task 3의 `reference()`(기존 기호 도형·머리 위 여유), Task 4의 `PALETTE`·상한·`SHOW_FRAMES`.
- Produces:
  - `STYLES = {"reuse": "기존 스타일 활용 우선", "new": "스타일을 따른 채 새로 추가"}`, 기본 `"reuse"`.
  - `build_messages(request, base, image, style="reuse", previous=None)`, `generate(request, base, image, style="reuse", previous=None)`. `previous`는 이어서 고칠 시안의 정리된 편집 층(dict). 모르는 style은 MotionAIError.
  - 지시문: 「Graphics: only the comic marks…(no new drawings)」 규칙을 바꾼다 — 기존 기호·효과로 되면 그것을 쓰고(`reuse`), 아니면 `graphics`로 기존 기호의 스타일대로 새로 그린다(`new`이면 요청에 맞는 새 그림을 먼저 생각). 플랫(면 또는 선 하나, 테두리·하이라이트·그라데이션 없음), 팔레트(이름: hex), 크기 범위(`markMax`), 선 굵기(`strokes`), 기준점 다섯과 그 뜻, 기준점별 캔버스 안 여유(대표 얼굴에서 r 단위 상하좌우), 경로 명령 `M L H V C Q Z`만, 상한, 등장·퇴장(튀어나와 자리 잡고 줄어들며 사라짐, `SHOW_FRAMES` 이상), 예시로 `reference()["marks"]`의 도형(기호 자리 기준 r 단위).
  - 레퍼런스 이미지 줄: 분위기·자세·타이밍에 더해 새 그림의 모양도 참고하되, 그대로 따라 그리지 않고 이 스타일(플랫, 팔레트)로 다시 그린다.
  - 사용자 글: `previous`가 있으면 `The draft to change (keep all the request does not ask to change, its graphics' shapes too):\n<json>`를 요청 뒤에 넣는다. 방식은 `Style: reuse|new — <뜻>` 한 줄.
  - fake 모드: 요청이 예시와 같으면 그 예시(불꽃 포함)를 돌려준다(지금처럼).

- [ ] **Step 1: 실패하는 시험.**

```python
def test_the_system_text_teaches_graphics_from_the_reference():
    t = motion_ai.system_text()
    assert "graphics" in t and motion_graphics.PALETTE["mark_red"] in t and "no new drawings" not in t
    assert all(name in t for name in motion_graphics.ANCHORS)

def test_the_style_and_the_draft_to_change_go_into_the_request():
    _, content = motion_ai.build_messages("더 천천히", None, None, style="new", previous={"keys": [], "graphics": []})
    text = content[-1]["text"]
    assert "Style: new" in text and "The draft to change" in text

def test_an_unknown_style_is_refused():
    with pytest.raises(motion_ai.MotionAIError):
        motion_ai.build_messages("웃기", None, None, style="wild")

def test_the_flame_example_cleans_without_fixes():
    ex = next(e for e in motion_ai._examples() if e.get("edit", {}).get("graphics"))
    base = catalog_rig.all_motions()[ex["base"]]
    _, fixes = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
    assert fixes == []
```
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_ai.py -v` → FAIL
- [ ] **Step 3:** 구현. 지시문이 길어진 만큼(문자 수) 시험 출력에 한 번 찍어 두고, 기존 기호 예시 양을 정한다(대략 기존 지시문의 1.5배 안).
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion maker: the AI is taught to draw new graphics in the marks' style, told which way the designer prefers, and given the draft to change`

### Task 9: 서버 — 방식, 이어서 고치기, 시안의 그림

**Files:**
- Modify: `tools/studio_server.py`(`clean_create`, `create_inputs`, `run_create`, 머리 설명의 엔드포인트 목록)
- Test: `tests/test_motion_create_server.py`

**Interfaces:**
- Consumes: Task 8의 `generate(..., style, previous)`, Task 6의 `preview_svg`.
- Produces:
  - `POST /api/motion-create {request, base?, image?, style?: "reuse"|"new", fromDraft?: draftId}`. `fromDraft`가 있으면 그 시안의 `base`가 베이스가 되고(`base`를 함께 보내면 무시), 그 시안의 `edit`이 `previous`. 모르는 style·없는 시안은 400.
  - 시안 기록·작업 결과에 `style`, `from`(이어 고친 시안 id 또는 None), `graphics: [{"name", "anchor", "svg"}]`(svg는 `preview_svg`, 서버가 다시 쓴 것)를 더한다.

- [ ] **Step 1: 실패하는 시험.**

```python
def test_a_make_carries_its_style_and_its_graphics(server_fake):   # (MOTION_AI=fake, 불꽃 예시 요청)
    r = make(server_fake, {"request": FLAME_REQUEST, "base": "angry", "style": "new"})
    assert r["style"] == "new" and r["graphics"][0]["name"] and r["graphics"][0]["svg"].startswith("<svg")

def test_a_make_from_a_draft_keeps_its_base_and_sends_its_edit(server_fake, monkeypatch):
    seen = {}
    monkeypatch.setattr(motion_ai, "generate", spy(seen))
    first = make(server_fake, {"request": FLAME_REQUEST, "base": "angry"})
    make(server_fake, {"request": "더 천천히", "fromDraft": first["draftId"], "base": "smile"})
    assert seen["base"].name == "angry" and seen["previous"] == first["edit"]

def test_an_unknown_style_or_draft_is_400(server_fake):
    ...
```
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_create_server.py -v` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion maker server: a make takes the designer's way with graphics and a draft to go on from, and a draft shows its graphics redrawn by the studio`

### Task 10: 제작 화면 — 방식 메뉴, 이어서 고치기, 「새 그림」 칸

**Files:**
- Modify: `catalog/studio/create.js`, `catalog/studio/index.html`, 스튜디오 CSS(제작 화면 스타일이 있는 파일)
- Test: `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`

**Interfaces:**
- Consumes: Task 9의 요청 필드와 결과 필드.
- Produces:
  - 요청 칸 옆 `<select id="create-style">`: 「기존 스타일 활용 우선」(기본, `reuse`), 「스타일을 따른 채 새로 추가」(`new`). 보낼 때 `style`.
  - 시안 목록의 각 시안에 「이어서 고치기」 버튼: 누르면 요청 칸 위에 「v3을 이어서 고치는 중 ✕」 칩이 보이고 베이스 고르기는 그 시안의 베이스로 고정·비활성. 다음 「만들기」가 `fromDraft`를 보낸다. ✕나 만들기 뒤에 칩이 사라진다.
  - 시안 목록 줄에 방식(「활용 우선」/「새로 추가」)과 이어 고친 원본(「v1에서」)이 보인다.
  - 보이는 시안 아래 「새 그림」 칸: 그림마다 이름·기준점 이름(한국어: 기호 자리·이마·머리 위·왼쪽 볼·오른쪽 볼)과 `<img src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}">`(크게, 96px 이상). 그림이 없으면 칸을 숨긴다.

- [ ] **Step 1: 실패하는 시험.** `viewer_create_logic.js`의 방식대로 요청 본문을 만드는 함수와 칩 상태를 시험한다(함수 이름은 `create.js`에 맞춰 공개).

```js
// 이어서 고치기 중이면 본문에 fromDraft가 있고 base는 그 시안의 것
assert.deepStrictEqual(createBody({request: "더 천천히", style: "new", continuing: {draftId: "abc", base: "angry"}}),
                       {request: "더 천천히", style: "new", fromDraft: "abc", base: "angry"});
// 그림 칸은 img data URL만 쓴다(innerHTML에 svg 글을 그대로 넣지 않음)
assert.ok(graphicHtml({name: "flame", anchor: "top", svg: "<svg/>"}).includes('src="data:image/svg+xml'));
```
- [ ] **Step 2:** `../../../.venv/bin/python -m pytest tests/test_motion_create_page.py -v` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion maker page: the designer picks how graphics are made, goes on from a draft, and sees each new graphic large`

### Task 11: 문서와 전체 확인

**Files:**
- Modify: `docs/motion-creator.md`(새 그림의 형식·기준점·정리 규칙·경고·이어서 고치기·방식, 하루 상한 삭제, 최대 토큰 값, 처음 값 표)
- Modify: `CLAUDE.md`(「모션 만들기」 절: 「새 그래픽은 열려 있지 않다」를 고치고 자주 틀릴 규칙 — AI 글을 SVG로 그대로 쓰지 않음, `with_graphics`는 리그 사본만, 그림 없는 모션의 결과는 그대로, 움직임 거리는 대표 얼굴 r의 px)
- Modify: `docs/emotion-motion-guide.md`가 기호 색 목록을 다루면 팔레트가 `motion_graphics.PALETTE`에서도 쓰인다는 한 줄

- [ ] **Step 1:** 문서를 고친다. 스튜디오 「점검」이 디자이너 모션을 그릴 때 새 그림이 보이는지 확인하고, 안 보이면 문서의 알려진 한계에 적는다.
- [ ] **Step 2:** 전체 시험: `../../../.venv/bin/python -m pytest tests/ -q`(약 15분, 백그라운드) → 전부 PASS
- [ ] **Step 3:** 엔진 기준: `engine/scripts/fixtures.sh` 뒤 `cd engine && cargo test` → PASS, `git status`에 기준 파일 변경 없음
- [ ] **Step 4:** 실제 확인(사용자 몫으로 넘길 준비): `MOTION_AI=fake`로 스튜디오를 띄워 불꽃 예시 요청 → 시안·미리보기·「새 그림」·저장·모션 탭 재생·로티 내보내기에서 오류 없이 도는지 서버 로그로 확인(화면 캡처로 확인하지 않음)
- [ ] **Step 5:** 커밋 `Docs: the motion maker's graphics, how they are checked, drawn and warned, and that the API has no daily limit`
