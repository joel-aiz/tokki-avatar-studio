# 엔진 패키지: 연기 계획 만들기와 실시간 대화 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 기기에서 새 메시지를 받아 두 아바타의 연기 계획을 만들고(파이썬 `perform`과 같은 값), 메시지가 하나씩 올 때 이어 붙여 재생한다.

**Architecture:** 파이썬 내보내기(`pipeline/engine_bundle.py`)가 규칙의 값(`rules`)과 단계별·대화별 기준을 쓴다. Rust 코어에 난수(`pyrandom.rs`),
글 처리(`text.rs`), 규칙 데이터(`rules.rs`), 감정 고르기(`feeling.rs`), 입 모양(`mouth.rs`), 연기자(`actor.rs`), 대화(`chat.rs`)를 더한다.
`actor.rs`가 만든 계획은 지금의 `Performance`이고 재생·그리기는 그대로 쓴다. 엔진의 `play`에 갈아탈 때 섞기를 더한다.

**Tech Stack:** Python 3(이 저장소의 파이프라인), Rust 1.99(serde, serde_json preserve_order + float_roundtrip, tiny-skia, thiserror), UniFFI 0.28,
wasm-bindgen, SwiftUI, Kotlin, Node.

**Spec:** `docs/superpowers/specs/2026-10-08-engine-acting-planner-design.md`

## 이 계획을 읽는 법

옮기는 일이다. **정답은 파이썬 소스다.** 각 작업은 옮길 함수의 위치, Rust 인터페이스, 데이터 형식, 시험을 적는다. Rust 본문은 파이썬을 줄 단위로
따라 쓴다. 다르게 나오면 Rust를 고친다. 허용 오차를 넓히거나 경우를 빼서 통과시키지 않는다. 파이썬 연기 규칙(`pipeline/acting.py`,
`chat_classify.py`, `face_channels.py`, `expressions.py`, `motions.py` 등)은 고치지 않는다.

## Global Constraints

- 고치는 파이썬 파일은 `pipeline/engine_bundle.py`와 `tests/test_engine_bundle.py`뿐이다.
- 묶음 형식 버전은 작업 4에서 3이 된다. 연기 계획의 형식 버전은 1 그대로다.
- 엔진 core에는 플랫폼 코드·네트워크·파일 읽기·타이머·스레드가 없다. 시각은 앱이 준다.
- 파이썬과 같은 값을 위해: 글자는 코드 포인트 단위(`Vec<char>`), 순서가 있는 맵(파이썬 dict의 넣은 순서), 파이썬의 `round(x, n)`·`f"{x:.2f}"`와 같은
  반올림, 같은 계산 순서, 계산은 `f64`.
- 계획 값 비교의 허용 오차: 시각과 값 1e-9, 구조(층·채널·키 개수·순서, 몸짓·기호·효과 목록, 대사)는 정확히. 한쪽에만 있으면 실패.
- 옮기지 않는 입력(목소리 `voice`, 글자 단위 도착 `stream`, `me`가 없는 대본)은 오류.
- 잘못된 데이터(묶음, 입력)는 오류로 돌려준다. 패닉하지 않는다.
- 정규식 엔진 크레이트를 넣지 않는다. SHA-1은 직접 구현하거나 작은 순수 Rust 크레이트(`sha1`)를 쓴다.
- 생성물(`engine/fixtures/out/`, 빌드 결과)은 커밋하지 않는다.
- 커밋 제목은 바뀐 것을 영어 문장으로. 메시지 끝에 다음 두 줄:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013FcUx5VsB7P5Jgm9SoxmkS`
- 화면 확인은 스크린샷으로 하지 않는다. 숫자·로그로 확인하고 화면은 사용자가 본다.

## Review Focus

1. 글의 경계: 빈 글, 공백만, 태그만(`[윙크]`), 이모지만, 링크만, 2,000자, 줄바꿈 여러 개, 닫히지 않은 `[`, 숫자가 아닌 태그 값(`[기쁨:abc]`)에서
   패닉 없이 파이썬과 같은 결과 또는 오류 → 작업 5, 8.
2. 메시지를 붙일 때 앞부분이 바뀌지 않음(모든 샘플, 모든 붙이는 지점) → 작업 9.
3. 갈아탈 때 튀지 않음(말하는 중, 듣는 중, 쉬는 중, 깜빡이는 중) → 작업 10.
4. `say`가 실패하면 대화의 상태가 그대로이고 재생 중인 계획도 그대로 → 작업 9.
5. 도착 시각이 과거·NaN·아주 먼 미래일 때, `plans(now)`의 `now`가 뒤로 갈 때 → 작업 9.

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `pipeline/engine_bundle.py` | (변경) `rules_data()`, 단계별·대화별 기준 쓰기, 형식 버전 3 |
| `engine/core/src/pyrandom.rs` | (신규) 파이썬과 같은 난수, SHA-1 씨앗 |
| `engine/core/src/rules.rs` | (신규) `rules`의 타입과 검사 |
| `engine/core/src/text.rs` | (신규) 코드 포인트 문자열 도우미, 한글 음절, 문장 조각, 태그, 링크, 이모지 |
| `engine/core/src/feeling.rs` | (신규) 감정 고르기, 줄 읽기, 레시피, 예산, 분위기, 줄여 연기하기 |
| `engine/core/src/mouth.rs` | (신규) 음절별 입 모양과 박자 |
| `engine/core/src/actor.rs` | (신규) 한 아바타의 계획 |
| `engine/core/src/chat.rs` | (신규) 대화 상태와 이어 붙이기 |
| `engine/core/src/performance.rs`, `engine.rs`, `bundle.rs`, `lib.rs` | (변경) 코드에서 계획 만들기·JSON 쓰기·원점, 섞기, 형식 3, `Arc<Shared>` |
| `engine/core/tests/planner_*.rs`, `chat.rs` | (신규) 값 비교, 성질 시험 |
| `engine/ffi/mobile`, `engine/ffi/web` | (변경) `Chat` API |
| `engine/web`, `engine/apple/Example`, `engine/android/app` | (변경) 입력해서 연기하는 화면 |
| `engine/README.md`, `docs/face-acting.md`, `CLAUDE.md` | (변경) 사용법, 잰 숫자 |

기준 파일(모두 `engine/fixtures/out/planner/` 아래, 커밋하지 않음):

| 파일 | 내용 | 만드는 작업 |
|---|---|---|
| `random.json` | `[{"seed": int 또는 "text": 문자열, "random": [..], "choice": [..], "uniform": [[a, b, v]..]}]` | 2 |
| `sentences.json` | `[{"text", "emotion"?, "intensity"?, "beats"?, "hidden"?, "sentences": [{text, end, emotion: [[이름, 무게]], intensity, tags, tagged, plain, face, act, sure, hold}]}]` | 2 |
| `mouths.json` | `[{"text", "t0", "rate", "syllables": [[t0, t1, 입 모양, 시작에 입술 닫힘, 끝에 입술 닫힘]], "stop", "beats": [...]}]` | 2 |
| `lines.json` | `[{"lines": [...], "moods": with_moods 결과의 줄별 mood·moods·asked, "budget": 줄별 예산 결과, "at_once": 줄여 연기한 결과}]` | 2 |
| `chats/<id>.json` | `{"chat": {"lines": [{who, text, emotion?, intensity?, beats?, hidden?, reaction?}], "at_once": bool, "rate"?}, "plans": {"me": 연기 계획, "other": 연기 계획}}` | 2 |
| `chats/index.json` | 대화 id 목록과 묶음(`samples`, `rules`, `corpus`, `edges`, `solo`) | 2 |

---

### Task 1: 규칙의 값 내보내기 (파이썬)

**Files:** Modify `pipeline/engine_bundle.py`(`rules_data()`, `shared_data()`에 `"rules"`), `tests/test_engine_bundle.py`

이 작업은 더하기만 한다(형식 버전은 그대로 2).

**Produces:** `rules_data() -> dict`
- `acting.py`의 **대문자 모듈 상수를 파이썬 이름 그대로** 담는다: 숫자, 문자열, 그리고 그것들의 리스트·튜플·dict(넣은 순서 유지). `set`·`frozenset`은
  정렬한 리스트로(`CLOSE`는 쌍의 리스트로). `Behavior`(dataclass)는 필드 dict로(`BEHAVIORS: {이름: {필드: 값}}`). 튜플 키 dict(`JOIN`)는
  `[[face, act], feel]` 쌍의 리스트로. 정규식(`re.Pattern`)과 함수는 담지 않고 `"_notData"`에 이름을 적는다.
- `chat_classify.py`에서: `PLAIN_LEVEL`, `V2_LEVELS`, `LEVELS`, `REACTIONS`, `FACE_MIN_P`, `CUE_MIN_P`, `FEELS`, `CUES`(판정 입력을 검사할 때 쓴다).
- `"gestureInfo": {이름: {"frames": m.frames, "faceSpan": [on, off]}}`(계획이 몸짓 사이 간격과 길이를 정할 때 읽는 값. 이름은 `acting_data()`의 몸짓과 같다),
  `"markInfo": {이름: {"frames": f1 - f0, "fps": m.fps}}`(`acting.mark_clip`), `"effectHides": [부품을 숨기는 효과 이름]`(`effect_clip(name)[3]`이 비어 있지 않은 것).
- `"expressions"`: `acting.LABELS`의 이름 목록(판정 입력의 감정 이름 검사).

- [ ] **Step 1: 실패하는 시험:**
  - `test_every_constant_the_actor_reads_is_in_the_rules`: `perform`, `speak_span`, `parse_line`, `classify`, `syllable_mouths`, `mouth_beats`,
    `char_mouth`, `intonation`, `budget`, `ladder`, `blend`, `behavior`, `with_moods`, `mood_step`, `mood_worn`, `felt_step`, `heard_of`, `at_once`,
    `direct`, `ask`, `question_kind`, `raspberry`, `wink`, `micro`, `bow_head`, `shake_head`, `emoji_feeling`, `recipe`, `matched`, `point_of`, `plain`,
    `says`, `first_word`, `shield`, `unshield`, `link_chars`, `syllable_chars`, `laugh_chars`, `opening`, `close`, `as_mix`, `rule_gestures`의 소스에서
    읽는 `acting.py`의 대문자 이름이 모두 `rules_data()`의 키이거나 `_notData`에 있다.
  - `test_the_rules_keep_the_order_and_the_shapes`: `KEYWORDS`의 키 순서가 파이썬과 같음, `BEHAVIORS["neutral"]`에 `blink_every`·`speed`가 있음,
    `JOIN`이 쌍의 리스트, `json.dumps`가 됨, `gestureInfo["wave"]["frames"] == acting.gesture_motion("wave").frames`.
- [ ] **Step 2:** 실패 확인. **Step 3:** 구현. **Step 4:** 통과 확인, `engine/scripts/fixtures.sh`, `cd engine && cargo test` 통과(Rust는 모르는 키를 무시),
  `shared.json` 크기 변화를 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine bundle: the actor's constants, word lists and tables are written as the engine's rules`

---

### Task 2: 단계별·대화별 기준 내보내기 (파이썬)

**Files:** Modify `pipeline/engine_bundle.py`(`planner_fixtures(out)`, `write_fixtures`가 부름), `tests/test_engine_bundle.py`

**Produces:** 「기준 파일」 표의 파일들.
- `random.json`: 씨앗 20개(작은 수, 2^32 근처, 큰 수)와 글 20개(`int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)`가 씨앗)에 대해
  `random.Random(seed)`의 `random()` 200개, 새 생성기로 `choice((-1, 1))` 200개, 새 생성기로 `uniform(a, b)` 200개(여러 `a, b`), 그리고 섞어 부른 수열
  (`random`, `choice`, `uniform` 번갈아) 300개.
- `sentences.json`: `acting.parse_line`의 결과. 입력: 샘플·학습 대화의 모든 메시지 글 + 경계 글(빈 글, 공백, 태그만, 이모지만, 링크, 메일 주소, 소수,
  `Mr. Kim`, 줄임표, `~`, 전각 문장부호, 2,000자, 닫히지 않은 `[`, `[기쁨:0.8]`, `[슬픔 0.5]`, `[윙크]`, `[속마음:걱정]`, 영어·일본어 문장) + 판정 입력이
  있는 것(`beats`, `hidden`).
- `mouths.json`: `acting.syllable_mouths(text, t0, rate)`와 `mouth_beats(sylls)`의 결과. 글: 위에서 300개(웃음 `ㅋㅋㅋ`·`하하하`, 영어, 숫자 포함),
  `rate`는 `SYLLABLE`과 다른 값 둘.
- `lines.json`: 대화마다 `with_moods(lines, who_of)`의 줄별 `mood`·`moods`·`asked`, 줄마다 `budget(sentences, syllable)`, `at_once(sentences, unders, syllable)`의 결과.
- `chats/<id>.json`: 대화와 두 계획(`acting.perform(acting.chat_script(chat, who))`를 `chat_motions`처럼 같은 길이로 맞춘 것, `performance_json`).
  묶음:
  - `samples`: `catalog/chat_samples.json` 16개 × `at_once` 참·거짓.
  - `rules`: 규칙을 하나씩 거치는 대화(내보내기 코드 안에 둔다): 몸짓 태그 전부, 기호 12종을 띄우는 감정, 효과(지금의 `EFFECTS_CHAT`), `acting.LABELS`의 감정
    전부(`emotion`·`intensity` 지정), 질문과 예·아니오 대답, 웃음, 메롱, 윙크, 강조 단어, 「괜찮아」 뒤의 속마음, 이모지만 있는 메시지, 고맙다·미안하다.
  - `corpus`: `training/data/dialogues/*.jsonl`에서 씨앗 고정으로 고른 대화 300개. 메시지의 판정(`beats`, `hidden`, `reaction`, `rlv`)을
    `chat_classify.to_line_v2`로 줄의 필드로 바꾼다. `who`는 첫 화자를 `"other"`, 다른 쪽을 `"me"`로.
  - `edges`: 한 줄짜리, 같은 사람이 연달아 말하는 대화, 아주 긴 메시지, 빈 메시지가 낀 대화, 이모지만 있는 메시지.
  - `solo`: `samples`의 대화마다 모든 줄을 `"me"`가 말하는 것으로 바꾼 대화(말하는 갈래만. `me`의 계획만).
- 계획의 숫자는 반올림하지 않는다(정확한 값 비교).

- [ ] **Step 1: 실패하는 시험:** `planner_fixtures`가 파일들을 쓰고, `chats/index.json`의 묶음 크기가 맞고(samples 32, corpus 300, solo 32, rules·edges 각 5개 이상),
  아무 대화나 하나 골라 계획을 다시 만들면 파일의 계획과 같고(결정적), `sentences.json`에 경계 글이 들어 있다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. `engine/scripts/fixtures.sh`가 걸리는 시간과 `planner/` 폴더 크기를 보고에 적는다(2분, 100MB를 넘으면
  줄일 방법을 제안: 계획 JSON을 gzip으로 쓰지 말고 `corpus`의 크기를 환경 변수로 조절).
- [ ] **Step 5: 커밋** — `Engine bundle: the actor's steps and the plans of some hundreds of chats are written as the planner's references`

---

### Task 3: 파이썬과 같은 난수 (Rust `pyrandom.rs`)

**Files:** Create `engine/core/src/pyrandom.rs`; Modify `lib.rs`; Test `engine/core/tests/planner_random.rs`

**옮길 것:** CPython `random.Random`: MT19937(`init_genrand(19650218)` 뒤 `init_by_array(key)`: 정수 씨앗의 절댓값을 32비트 조각으로 나눈 배열),
`random()` = `(a >> 5) * 67108864 + (b >> 6)) / 9007199254740992`(a, b는 연속한 32비트 출력), `getrandbits(k)`, `_randbelow(n)`(`k = n.bit_length()`,
`getrandbits(k)`를 `n`보다 작을 때까지), `choice(seq)` = `seq[_randbelow(len(seq))]`, `uniform(a, b)` = `a + (b - a) * random()`. 씨앗: 글의 SHA-1
16진수 앞 8자리를 정수로.

**Produces:**
```rust
pub struct PyRandom { /* mt: [u32; 624], index */ }
impl PyRandom {
    pub fn new(seed: u64) -> PyRandom;
    pub fn random(&mut self) -> f64;
    pub fn below(&mut self, n: u32) -> u32;          // _randbelow
    pub fn choice<T: Copy>(&mut self, items: &[T]) -> T;
    pub fn uniform(&mut self, a: f64, b: f64) -> f64;
}
pub fn seed_of(text: &str) -> u64;                  // int(sha1(utf-8).hexdigest()[:8], 16)
```

- [ ] **Step 1: 실패하는 시험:** `random.json`의 모든 수열이 비트까지 같다(`f64::to_bits`), 글의 씨앗이 같다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: random draws are Python's own, seeded by a text as the actor seeds them`

---

### Task 4: 규칙 데이터 읽기, 형식 버전 3, 공통 데이터 나눠 쓰기 (Rust)

**Files:** Create `engine/core/src/rules.rs`; Modify `bundle.rs`, `engine.rs`, `lib.rs`, 관련 시험; Modify `pipeline/engine_bundle.py`(`FORMAT_VERSION = 3`), `tests/test_engine_bundle.py`

- `Rules`: 작업 1의 `rules`를 타입으로. 파이썬 이름을 `serde(rename)`으로 받는다. 순서가 뜻이 있는 dict는 순서를 지키는 형태(`Vec<(String, T)>` 또는
  `serde_json::Map`)로. `Rules::check`: 필수 값의 존재와 범위(나눗셈에 쓰는 값 > 0, 구간의 lo <= hi, 감정·몸짓·기호 이름이 `acting`·`face` 데이터에 있음).
- `Shared.rules: Rules` 필수. `FORMAT_VERSION = 3`(파이썬과 Rust 함께). 버전 시험의 「다른 버전」을 4로.
- `Bundle`이 `Arc<Shared>`를 들고 엔진은 그 `Arc`를 복제한다(엔진마다 통째로 복사하지 않음).

- [ ] **Step 1:** 시험을 먼저 고치고 더한다: 파이썬(버전 3), Rust(버전, `rules` 없음·깨짐 → `Format`, 엔진 둘이 같은 `Arc<Shared>`를 가리킴:
  `Arc::ptr_eq`). **Step 2~4:** 실패 확인, 구현, `engine/scripts/fixtures.sh`, `cargo test` 전체 통과, 웹 비교(`build-web.sh`, `parity.mjs`) 통과.
- [ ] **Step 5: 커밋** — `Engine: the actor's rules are read from the bundle (format 3), and engines share the bundle's data`

---

### Task 5: 글과 감정 (Rust `text.rs`, `feeling.rs`)

**Files:** Create `engine/core/src/text.rs`, `feeling.rs`; Modify `lib.rs`; Test `engine/core/tests/planner_sentences.rs`

**옮길 것 (`pipeline/acting.py`):** `jamo`(251), `TAG`와 문장 조각 정규식·`WIDE_ENDS`·`NOT_AN_END`·`LINK`·`shield`/`unshield`/`link_chars`(398~425),
`emoji_feeling`(432), `says`와 `KEYWORD_GUARDS`(294~305), `classify`(344), `plain`(337), `point_of`(331), `as_mix`(368), `rule_gestures`(384),
`parse_line`(447~510), `sentences_of`(442), `recipe`·`matched`(87~103), `first_word`(1027), `blend`(1297), `ladder`(1226), `close`(1254), `budget`(1258),
`behavior`(1543), `mood_step`·`mood_worn`·`heard_as`·`felt_step`·`heard_of`·`with_moods`(1415~1490), `at_once`(308).

**Produces:**
```rust
// feeling.rs
pub struct Sentence { pub text: Vec<char>, pub end: Vec<char>, pub emotion: Mix /* ordered [(name, weight)] */, pub intensity: f64,
    pub tags: Vec<String>, pub tagged: bool, pub plain: bool, pub face: Option<String>, pub act: Option<String>, pub sure: Option<f64>,
    pub hold: bool, pub cap: Option<f64>, pub start: f64, pub stop: f64 /* + syllables (Task 6's type) */ }
pub struct LineIn { pub who: String, pub text: String, pub emotion: Option<EmotionIn>, pub intensity: Option<f64>,
    pub beats: Option<Vec<Option<BeatIn>>>, pub hidden: Option<HiddenIn>, pub reaction: Option<ReactionIn>, pub at: Option<f64> }
pub fn parse_line(rules: &Rules, text: &str, emotion: Option<&EmotionIn>, intensity: Option<f64>, beats: Option<&[Option<BeatIn>]>,
                  hidden: Option<&HiddenIn>) -> Result<Vec<Sentence>, EngineError>;
pub fn with_moods(rules: &Rules, lines: &[LineIn], everyone: &[String]) -> Result<Vec<Moods>, EngineError>;   // everyone: None in Python = who appears
pub fn budget(rules: &Rules, sentences: &[Sentence], syllable: f64) -> BTreeMap<usize, (Mix, f64)>;
pub fn at_once(rules: &Rules, sentences: Vec<Sentence>, unders: Vec<Option<(Mix, f64)>>, syllable: f64) -> (Vec<Sentence>, Vec<Option<(Mix, f64)>>);
```
`with_moods`는 파이썬과 같게 「대본에 나온 사람」으로도, 고정한 참가자 목록으로도 부를 수 있어야 한다(작업 9가 뒤의 것을 쓴다).

**주의:** 파이썬의 `re`가 하던 판정을 함수로 옮긴다. `\w`는 유니코드 글자·숫자·밑줄. `str.split()`, `str.strip()`은 유니코드 공백. 태그 값이 숫자가
아니면 파이썬은 `ValueError`다: Rust는 `EngineError`로(기준에는 넣지 않는다). `max(mix, key=mix.get)`은 동점에서 먼저 넣은 것.

- [ ] **Step 1: 실패하는 시험:** `sentences.json`의 모든 경우에서 문장 목록이 정확히 같다(글·끝·태그·불리언은 같음, 숫자는 1e-12). `lines.json`의
  분위기·예산·줄여 연기하기가 같다. Review Focus 1의 글들이 패닉 없이 끝난다(오류이거나 파이썬과 같은 결과).
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 비교한 경우 수를 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine core: a line is split and felt as the actor does: sentences, tags, the word rules, the recipes, the mood`

---

### Task 6: 입 모양 (Rust `mouth.rs`)

**Files:** Create `engine/core/src/mouth.rs`; Modify `lib.rs`; Test `engine/core/tests/planner_mouths.rs`

**옮길 것:** `syllable_chars`(512), `laugh_chars`(519), `syllable_mouths`(524~560), `intonation`(587), `opening`(599), `mouth_beats`(603~634),
`char_mouth`(636~650)과 그 상수(`VOWEL_MOUTH`, `LATIN_MOUTH`, `LIPS_SHUT`, `LAUGH_*`, `MOUTH_*`).

**Produces:**
```rust
pub struct Syllable { pub t0: f64, pub t1: f64, pub pose: Vec<(String, f64)> /* incl. the laugh mark */, pub shut_start: bool, pub shut_end: bool }
pub fn syllable_mouths(rules: &Rules, text: &[char], t0: f64, rate: f64) -> (Vec<Syllable>, f64);
pub fn syllable_chars(text: &[char]) -> Vec<usize>;
pub struct MouthBeat { pub a: f64, pub b: f64, pub peak: f64, pub pose: Vec<(String, f64)>, pub shut_start: bool, pub shut_end: bool }
pub fn mouth_beats(rules: &Rules, sylls: &[Syllable]) -> Vec<MouthBeat>;
pub fn intonation(rules: &Rules, n: usize, count: usize, end: &[char]) -> f64;
pub fn opening(pose: &[(String, f64)]) -> f64;
```

- [ ] **Step 1: 실패하는 시험:** `mouths.json`의 모든 경우에서 음절 목록과 박자 목록이 같다(시각·값 1e-12, 구조 정확히).
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: the mouth opens syllable by syllable and beat by beat as the actor's`

---

### Task 7: 말하는 쪽의 계획 (Rust `actor.rs`)

**Files:** Create `engine/core/src/actor.rs`; Modify `performance.rs`(코드에서 `Performance` 만들기, `to_json()`), `lib.rs`; Test `engine/core/tests/planner_plans.rs`

**옮길 것:** `perform`(1570~2189) 가운데 **듣는 갈래(1684~1735)와 `speak_span`을 뺀 전부**: 준비, 안쪽 함수(`emotion_to`, `mood_from`, `gesture`, `onset`,
`mark`, `glance`), 이모지만 있는 줄, 말하는 줄 전체(문장 반복), 줄 끝의 한숨, 마무리(쉬는 얼굴로, 길이, 감정 곡선, 깜빡임, 눈 떨림, 흔들림).
그리고 `wink`(987), `raspberry`(1001), `direct`(1035), `bow_head`(1070), `shake_head`(1077), `question_kind`(1105), `ask`(1116), `micro`(1208).
목소리(`voice`)와 글자 단위 도착(`cps`) 갈래는 옮기지 않는다(그 입력이면 오류).

**Produces:**
```rust
pub struct Script { pub lines: Vec<LineIn>, pub me: String, pub rate: Option<f64>, pub toward: Option<f64>, pub at_once: bool, pub until: Option<f64>,
                    /* Task 9 adds: everyone, horizon, origin, carried mood */ }
pub fn perform(shared: &Shared, script: &Script) -> Result<Performance, EngineError>;
impl Performance { pub fn to_json(&self) -> serde_json::Value; }   // the same shape performance_json writes
```
`Curves`에 키를 더하는 함수(`add`, `pulse`)가 필요하다. `Curves::value`는 깜빡임을 놓을 때 쓴다(`accent.value("wink", …)`).

**순서가 결과를 바꾼다:** 난수는 줄마다 `seed_of(f"{line_no}:{speaker}:{text}")`로 새로 만들고, 그 줄 안에서 뽑는 **순서**가 파이썬과 같아야 한다
(대답 전 시선 `random()` → `glance`의 `choice` 둘 → 문장마다 `asym`의 `choice`·`uniform` → … → 입 박자마다 `random()` → 문장 사이 시선 `random()` …).
깜빡임(`seed + 1`), 눈 떨림(`seed + 2`), 흔들림(`seed + 3`)은 첫 글의 씨앗에서. 문장 끝 깜빡임은 `seed_of(f"end {e:.2f}")`.

- [ ] **Step 1: 실패하는 시험:** `chats/index.json`의 `solo` 묶음 전부에서 `perform(shared, script).to_json()`이 파일의 `plans.me`와 같다(Global Constraints의
  허용 오차). 다를 때 메시지: 대화 id, 층, 채널, 몇 번째 키, 두 값. 비교 도우미 `assert_plan(got, want, label)`를 `tests/common/mod.rs`에 둔다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 막히면 층 하나씩 맞춘다: `lines`(시각) → `mouth` → `emotion` → `body` → `head`·`accent` → `gaze`·`look` →
  몸짓·기호·효과 → `blink` → `saccade` → `alive` → 길이. 파이썬 쪽 값은 `.venv/bin/python`으로 그 대화를 다시 돌려 찍는다.
- [ ] **Step 5: 커밋** — `Engine core: a speaker's plan is made from its lines as the actor makes it`

---

### Task 8: 듣는 쪽과 두 사람의 대화 (Rust `actor.rs`)

**Files:** Modify `engine/core/src/actor.rs`; Test `engine/core/tests/planner_plans.rs`(추가), `engine/core/tests/acting_render.rs`(추가)

**옮길 것:** `perform`의 듣는 갈래(1684~1735), `speak_span`(2224: 그 줄만 `_from`·`_timing`으로 계획해 시각을 얻는다), `chat_script`(2232),
`chat_motions`의 길이 맞추기(2241~2244: 두 계획 중 긴 쪽의 길이를 `until`로 다시 계획).

**Produces:**
```rust
pub struct ChatIn { pub lines: Vec<LineIn>, pub rate: Option<f64>, pub at_once: bool }
/// Both avatars' plans of a chat, as long as each other (acting.chat_motions).
pub fn perform_chat(shared: &Shared, chat: &ChatIn) -> Result<(Performance /* me */, Performance /* other */), EngineError>;
```
`CHAT_SIDES`(나 −1, 상대 +1)와 `CHAT_LOOK`으로 `toward`를 정한다.

- [ ] **Step 1: 실패하는 시험:**
  - `chats/index.json`의 `samples`, `rules`, `corpus`, `edges` 묶음 전부에서 두 계획이 파일과 같다. 비교한 대화 수와 키 수를 찍는다.
  - Review Focus 1: 경계 글이 낀 대화가 패닉 없이 끝난다.
  - 그림: 지금의 `acting_render.rs`가 파이썬 계획 파일을 재생해 비교하는 순간들을, 같은 샘플의 글에서 **기기에서 만든 계획**으로도 비교한다(같은 기준).
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: a chat is planned for both avatars, the listener over the speaker's own times, as the actor plans it`

---

### Task 9: 대화 상태와 이어 붙이기 (Rust `chat.rs`)

**Files:** Create `engine/core/src/chat.rs`; Modify `actor.rs`(도착 시각, 빈 시간, 끝 미루기, 고정 참가자, 이어받은 분위기), `performance.rs`(원점), `lib.rs`;
Test `engine/core/tests/chat.rs`

**새 규칙(설계 문서 2):**
- 줄의 `at`: 그 줄은 `max(t, at + 시작 여유)`에 시작한다. 시작 여유 = `LEAD + EASE_IN + TAKE의 마지막 시각 + 0.05`(`rules`에서 계산).
- 빈 시간: 줄을 시작하려는 시각이 앞 줄 뒤의 `t`보다 `EASE_IN + 0.3`초 넘게 뒤면, 그 사이에 파이썬이 대본 끝에서 하는 것(`emotion_to({}, rest_at)`,
  `mood_from({}, 0.0, rest_at)`, `rest_at`은 대본 끝의 식 그대로 그 시점의 값으로)을 놓고 `t`를 그 시각으로 옮긴다. 아니면 그대로 잇는다.
- 끝 미루기: `until = max(until, now + 60)`.
- 참가자: `with_moods`에 `["me", "other"]`를 준다.
- 긴 대화: `plans(now)`에서, 원점부터 600초가 넘었고 `now`가 마지막 줄의 끝 + 2초 뒤면(쉬는 중) 넘긴다: 지난 줄들을 접어 두고(줄 수, 각자의 분위기,
  첫 글) `now`를 새 원점으로 한다. 뒤의 계획은 접은 줄 없이 만들되 줄 번호와 분위기와 첫 글의 씨앗을 이어받는다. `Performance`가 원점을 가진다.

**Produces:**
```rust
pub enum Who { Me, Other }
pub struct Labels { pub emotion: Option<EmotionIn>, pub intensity: Option<f64>, pub beats: Option<Vec<Option<BeatIn>>>, pub hidden: Option<HiddenIn>, pub reaction: Option<ReactionIn> }
pub struct Chat { /* shared: Arc<Shared>, lines, origin, folded state */ }
impl Chat {
    pub fn new(bundle: &Bundle) -> Chat;
    pub fn say(&mut self, who: Who, text: &str, at: f64, labels: Option<Labels>) -> Result<(), EngineError>;   // state untouched on error
    pub fn plans(&mut self, now: f64) -> Result<(Arc<Performance>, Arc<Performance>), EngineError>;            // (me, other); may fold a long chat
    pub fn lines(&self) -> Vec<ChatLine>;        // who, text, start, end (app clock)
    pub fn said(&self, now: f64) -> Option<(usize, u32)>;
}
impl Performance { pub fn origin(&self) -> f64; }   // seek(now) reads the plan at now − origin
```
`say`의 오류: 글 2,000자(코드 포인트) 초과, 줄 수·계획 상한 초과, `at`이 유한하지 않거나 앞 줄의 `at`보다 작음, 판정의 이름이 묶음에 없음.

- [ ] **Step 1: 실패하는 시험:**
  - `no_arrival_times_is_the_actors_chat`: `at` 없이(시험용 생성자) 만든 계획이 작업 8의 `perform_chat`과 같다.
  - `a_message_joined_changes_nothing_before_it`(Review Focus 2): 샘플 16개 각각, 메시지를 실제 채팅처럼 붙여 간다(메시지 k의 `at`은 앞 메시지가 끝난 뒤
    0~8초 사이의 씨앗 고정 난수, 일부는 앞 메시지가 끝나기 전). 붙일 때마다 `plans(at)`을 만들고, 직전 계획과 새 계획의 제어값
    (`body::controls_at`)이 `0..at`의 모든 30fps 프레임에서 1e-6 안으로 같다.
  - `waiting_is_alive`: 마지막 줄이 끝난 뒤 30초 동안 `blink`, `saccade`, 숨(root 크기)의 값이 변한다. 계획의 길이가 `now + 60` 이상이다.
  - `a_refused_message_leaves_the_chat_as_it_was`(Review Focus 4): 2,001자, NaN `at`, 앞 줄보다 이른 `at`, 모르는 감정 이름 → 오류, `lines()`와 다음
    `plans`가 오류 전과 같다.
  - `odd_times`(Review Focus 5): `at`이 1e12, `plans(now)`의 `now`가 직전보다 작음, `now`가 NaN → 오류이거나 0으로 보고 패닉 없음(어느 쪽인지 문서 주석에).
  - `a_long_chat_folds`: 15분 동안 30초마다 메시지를 붙인다. 넘어간 뒤 `Performance::origin() > 0`이고, 넘어가는 `now`의 앞뒤 프레임(직전 계획과 새 계획)에서
    얼굴 뼈·모양의 차이가 작다(숨·흔들림의 위상이 다시 시작되는 것만: 뼈 이동 3px, 회전 1°, 크기 2%, 모양 0.15 이내).
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 메시지 하나를 붙이고 계획하는 시간(release, 대화 길이 5·20·60개)을 재서 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine core: a chat takes its messages as they come: each joined after what was planned, the avatars alive while they wait`

---

### Task 10: 갈아탈 때 섞기 (Rust `engine.rs`)

**Files:** Modify `engine/core/src/engine.rs`, `controls.rs`(제어값 섞기); Test `engine/core/tests/chat.rs`(추가)

- `AvatarEngine::play_blended(performance: Arc<Performance>, blend: f64) -> Result<(), EngineError>`: 지금 재생 중인 계획과 시각을 「이전」으로 잡아 두고
  새 계획으로 바꾼다. `seek`의 시각이 바꾼 시각부터 `blend`초 안이면 제어값 = 이전 계획의 그 시각 제어값과 새 계획의 제어값을 섞은 것(뼈·모양·투명도·색의
  양을 선형으로, 한쪽에만 있는 값은 쉬는 값과. 색 이름이 다르면 새 쪽). `blend`가 0이거나 재생 중이 아니면 `play`와 같다. 섞는 동안에도 이전 계획은
  자기 원점으로 읽는다.
- `seek(now)`는 계획의 원점을 뺀 시각으로 읽는다.

- [ ] **Step 1: 실패하는 시험:**
  - `a_swap_does_not_jump`(Review Focus 3): 샘플 대화마다 여러 시각(말하는 중, 듣는 중, 쉬는 중, 깜빡임 0.05초 뒤)에 메시지를 붙이고 `play_blended(…, 0.2)`.
    갈아탄 프레임과 그 뒤 12프레임(60fps)에서 이웃 프레임 사이의 제어값 변화가, 같은 대화를 갈아타지 않고 재생할 때의 최대 프레임 간 변화의 1.5배를 넘지 않는다.
  - `equal_plans_blend_to_themselves`: 같은 계획으로 갈아타면 섞는 동안 제어값이 그대로다.
  - `blend_ends`: `blend`초가 지나면 새 계획의 값과 정확히 같다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: a new plan is taken up at the moment being played, blended in over a moment`

---

### Task 11: 모바일·웹 연결

**Files:** Modify `engine/ffi/mobile/src/lib.rs`, `tests/api.rs`, `engine/ffi/web/src/lib.rs`, `engine/web/test/parity.mjs`, `engine/apple/AvatarEngine/Tests/…/RenderTests.swift`

**Produces (UniFFI):** `Chat`(생성: `AvatarBundle`), `say(who: Who, text, at, labelsJson: String?) throws`, `plans(now) throws -> ChatPlans { me: Performance, other: Performance }`,
`lines() -> [SpokenLine]`, `said(seconds) -> Said?`; `SpokenLine`에 `mine: Bool`(자기 대사인지: `Performance.lines()`에서는 그 계획의 아바타 기준,
`Chat.lines()`에서는 「나」 기준)을 더하고 `speaker`는 뺀다; 엔진에 `play(performance:blend:)`.
웹: `new Chat(bundle)`, `say(mine: boolean, text, at, labelsJson?)`, `plans(now)` → `{me, other}`를 얻는 함수 둘(`planMe(now)`, `planOther(now)` 또는 한 객체),
`linesJson()`, `saidLine`, `saidChars`, 엔진 `playBlended(performance, blend)`.
`labelsJson`: `{"emotion"?, "intensity"?, "beats"?, "hidden"?, "reaction"?}`(작업 2의 `chat.lines`와 같은 필드).

- [ ] **Step 1: 실패하는 시험:** Rust api 시험(대화에 둘이 말하고 계획해 재생, 그림이 배경만은 아님, 오류가 던져짐), Swift 시험(같은 것 + 메시지 하나를 붙이고
  계획하는 평균 ms 출력), `parity.mjs`(샘플 3개의 글을 wasm에서 계획한 JSON이 맥의 계획 JSON과 같음: 맥 쪽은 core 시험이 `native/plan__<id>__<who>.json`으로 써 둔다).
- [ ] **Step 2~4:** 구현, `cargo test`, iOS 빌드와 시뮬레이터 시험, 웹 빌드와 비교, Android 빌드.
- [ ] **Step 5: 커밋** — `Engine for the apps: a chat takes messages and gives both avatars' plans from Swift, Kotlin and JS`

---

### Task 12: 웹 예제

**Files:** Modify `engine/web/index.html`, `engine/web/main.js`, `engine/web/test/example_smoke.mjs`

**화면(세 예제 공통, 설계 문서 5):** 두 아바타, 지금 말하는 대사와 지난 메시지 몇 개, 입력창, 「상대로 보내기」「나로 보내기」, 샘플 선택(그 대화의 글을
도착 시각 없이 한꺼번에 계획해 처음부터 재생), `계획 N ms · 그리기 N ms (두 명)`. 시계는 앱이 가진다(대화를 시작한 뒤 계속 흐름). 보내면 `say` → `plans(now)` →
두 엔진에 섞어 갈아타기(0.2초). 30초마다(또는 계획의 끝이 20초 안으로 오면) `plans(now)`를 다시 불러 끝을 미룬다. 오류는 화면에 글로. 로그: 메시지마다
계획 시간, 1초마다 프레임 시간. 샘플의 글은 묶음 옆의 `chat_samples.json`(작업 2가 기준 폴더에 복사해 둔 것)에서 읽는다.

- [ ] **Step 1:** `example_smoke.mjs`에 실패하는 확인을 더한다: 묶음을 읽고, 대화를 만들고, 메시지 셋을 시각을 올려 가며 보내고, 계획을 두 엔진에 갈아 태우고,
  프레임 60장을 그려 배경만은 아닌지와 오류 입력(2,001자)이 예외인지 본다.
- [ ] **Step 2~4:** 구현, `engine/scripts/build-web.sh`, 스모크와 `parity.mjs` 통과, `serve-web.sh`로 띄워 페이지와 파일이 200인지 확인.
- [ ] **Step 5: 커밋** — `Engine web example: a typed message is acted by both avatars`

---

### Task 13: iOS 예제

**Files:** Modify `engine/apple/Example/Sources/ContentView.swift`(필요하면 `project.yml`)

화면은 웹 예제와 같다(두 아바타, 대사와 지난 메시지, 입력창, 「상대로 보내기」「나로 보내기」, 샘플 선택, `계획 N ms · 그리기 N ms (두 명)`). 시계·끝 미루기·오류
표시·로그도 같다. 실행 인자 `-autodemo`가 있으면 시작할 때 샘플 하나를 메시지 단위로 2초 간격으로 보낸다(화면 없이 확인하는 용도).

- [ ] **Step 1~3:** 구현, `engine/scripts/build-ios.sh`, XcodeGen으로 프로젝트 생성, 시뮬레이터 빌드.
- [ ] **Step 4:** 시뮬레이터에서 `-autodemo`로 실행해 콘솔 로그에 메시지마다의 계획 시간과 프레임 시간이 찍히고 오류가 없는지 확인한다(스크린샷으로 확인하지 않는다).
- [ ] **Step 5: 커밋** — `Engine iOS example: a typed message is acted by both avatars`

---

### Task 14: Android 예제

**Files:** Modify `engine/android/app/src/main/java/dev/avatar/example/MainActivity.kt`(필요하면 레이아웃·Gradle)

화면은 웹 예제와 같다. 인텐트 extra `autodemo=true`면 시작할 때 샘플 하나를 메시지 단위로 2초 간격으로 보낸다.

- [ ] **Step 1~3:** 구현, `engine/scripts/build-android.sh`, `./gradlew assembleDebug`.
- [ ] **Step 4:** 에뮬레이터가 켜져 있으면 설치하고 `autodemo`로 실행해 `adb logcat -s avatar`에 계획 시간과 프레임 시간이 찍히는지 확인한다. 에뮬레이터를 켤 수 없으면
  빌드까지만 하고 보고에 그렇게 적는다(확인하지 않은 것을 확인했다고 쓰지 않는다).
- [ ] **Step 5: 커밋** — `Engine Android example: a typed message is acted by both avatars`

---

### Task 15: README, 가이드, 잰 숫자

**Files:** Modify `engine/README.md`, `docs/face-acting.md`(단계 표 6단계 줄), `CLAUDE.md`(엔진 절의 파일 목록에 `chat_classify.py`와 `catalog/recipes.json`, `catalog/chat_samples.json` 추가)

- 대화 API와 쓰는 법(시계, 도착 시각, 끝 미루기, 갈아탈 때 섞기, 긴 대화), 판정 입력 자리, 규칙이 데이터로 들어간 범위와 파이썬을 고친 뒤의 절차,
  옮기지 않은 것, 파이썬에 없는 새 규칙(빈 시간, 시작 여유, 고정 참가자)과 그 값.
- 잰 숫자: 값 비교한 대화·계획·키의 수, 메시지 하나를 붙이고 계획하는 시간(맥 release, iOS 시뮬레이터, Android 에뮬레이터, 대화 길이별),
  `shared.json`과 wasm의 크기 변화, 두 아바타 프레임 시간.
- [ ] 작성 → `cargo test`·파이썬 시험·웹 비교 통과 확인 → 커밋 `Engine: how a chat is planned and joined on the device, and the numbers measured`
