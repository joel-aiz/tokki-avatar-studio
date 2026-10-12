# 엔진 패키지: 기기에서 모델로 판정하기 (iOS) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** iOS 기기에서 연기 모델(v5)이 메시지를 판정하고, 그 판정으로 두 아바타가 스튜디오와 같은 연기를 한다.

**Architecture:** 엔진 코어의 `judge`가 모델에 보낼 요청(지시문·입력·문법)을 만들고 모델의 답을 줄의 판정으로 읽는다(파이썬 `chat_classify.py`의
v4 경로와 값 비교). Swift 패키지 `ActingModel`이 llama.cpp로 생성한다. iOS 예제가 판정이 끝난 뒤 `Chat.say`에 넣는다.

**Tech Stack:** Python 3(파이프라인), Rust 1.99(코어, UniFFI 0.28), Swift 5.9+(SwiftPM, SwiftUI), llama.cpp(커밋 `36a7391`, `llama.xcframework`).

**Spec:** `docs/superpowers/specs/2026-10-08-engine-acting-model-design.md`

## 이 계획을 읽는 법

앞 단계와 같다. 옮기는 부분의 정답은 파이썬 소스다. 다르게 나오면 Rust를 고친다. 허용 오차를 넓히거나 경우를 빼서 통과시키지 않는다.

## Global Constraints

- 고치는 파이썬 파일은 `pipeline/engine_bundle.py`와 `tests/test_engine_bundle.py`, 그리고 새로 만드는 기록 스크립트뿐이다. 연기 규칙과
  `pipeline/chat_classify.py`는 고치지 않는다.
- 엔진 코어에는 플랫폼 코드·네트워크·파일 읽기·타이머·스레드가 없다. 모델 실행은 코어 밖(Swift)이다.
- 파이썬과 같은 값: 글자는 코드 포인트 단위, 순서를 지키는 맵, `pynum::py_round`·`py_sum`, 같은 계산 순서, `f64`.
- 값 비교의 허용 오차: 글은 정확히, 숫자 1e-12. 판정으로 만든 계획은 1e-9(구조는 정확히).
- 잘못된 입력·데이터는 오류. 패닉하지 않는다. 오류 글과 로그에 사용자의 글과 모델의 답 글을 싣지 않는다.
- 모델 파일(`models/*.gguf`), `llama.xcframework`, 생성물(`engine/fixtures/out/`, 빌드 결과)은 커밋하지 않는다. 기록한 답 파일
  (`engine/fixtures/judge_recorded.json`)은 커밋한다(작고, 사용자 글이 아니라 학습용 대화의 글이다).
- 묶음 형식 버전은 3 그대로다(`rules`에 키를 더할 뿐이다).
- 정규식 크레이트를 넣지 않는다.
- 커밋 제목은 바뀐 것을 영어 문장으로. 메시지 끝에 다음 두 줄:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013FcUx5VsB7P5Jgm9SoxmkS`
- 화면 확인은 스크린샷으로 하지 않는다. 숫자·로그로 확인하고 화면은 사용자가 본다.

## Review Focus

1. 모델의 답이 깨졌을 때(줄 수 부족·초과, 모르는 표정·의도, 빈 글, 숫자 아닌 세기, 아주 긴 글, 토큰 조각의 합이 답 글과 다름, 로그 확률이 NaN·양수)
   패닉 없이 「판정 없음(규칙으로)」 또는 파이썬과 같은 결과 → 작업 2.
2. 걸러진 메시지가 어떤 경로로도 연기되지 않음(판정이 늦게 와도, 모델이 읽히는 중이어도) → 작업 6.
3. 메시지가 판정보다 빨리 올 때 순서가 지켜지고(`say`가 도착 순서대로), 도착 시각이 뒤로 가지 않음 → 작업 6.
4. 모델을 읽는 중·모델 없음·생성 실패·취소(새 대화를 열 때 진행 중이던 판정)가 앱을 멈추거나 이전 대화에 `say`하지 않음 → 작업 5, 6.
5. 토큰 확률이 llama-server와 같은 방식인지(임계값 앞뒤에서 약한 표정으로 갈리는 문장) → 작업 5.

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `pipeline/engine_bundle.py` | (변경) 판정 값 내보내기, 판정 기준 쓰기 |
| `tools/record_judge.py` | (신규) 맥의 llama-server로 답을 기록 |
| `engine/fixtures/judge_recorded.json` | (신규, 커밋) 기록한 답 60개 |
| `engine/core/src/judge.rs` | (신규) 요청 만들기, 답 읽기 |
| `engine/core/src/rules.rs`, `chat.rs`, `lib.rs` | (변경) 판정 값, `start_margin` 공개 |
| `engine/core/tests/judge.rs` | (신규) 값 비교 |
| `engine/ffi/mobile/src/lib.rs`, `tests/api.rs` | (변경) `judgeRequest`, `judgeRead`, `Chat.startMargin` |
| `engine/scripts/build-llama-apple.sh` | (신규) `llama.xcframework` 만들기 |
| `engine/apple/ActingModel/` | (신규) Swift 패키지: llama.cpp로 생성 |
| `engine/apple/Example/` | (변경) 모델로 판정해 연기 |
| `engine/README.md`, `docs/face-acting.md`, `CLAUDE.md` | (변경) 쓰는 법, 숫자 |

기준 파일(`engine/fixtures/out/planner/` 아래, 커밋하지 않음):

| 파일 | 내용 |
|---|---|
| `judge_requests.json` | `[{"text", "context": [[mine, text]], "request": null 또는 {"system", "user", "grammar", "max_tokens", "count"}}]` |
| `judge_answers.json` | `[{"text", "answer", "tokens": [[piece, logprob]] 또는 null, "line": to_line의 결과에서 who·text를 뺀 것 {"beats"?, "hidden"?, "reaction"?, "blocked"?} 또는 "rule"(판정 없음), "category", "severity"}]` |
| `judge_chats/<id>.json` | `{"chat": {...}, "answers": [줄마다 {"answer", "tokens"}], "plans": {"me", "other"}}` (20개) |

---

### Task 1: 판정 값과 기준 내보내기 (파이썬)

**Files:** Modify `pipeline/engine_bundle.py`, `tests/test_engine_bundle.py`

**Produces:**
- `rules_data()`에 `chat_classify`의 값: `PROMPT_V4`, `FACES`, `ACTS`, `CATEGORIES`, `HOLD`, `MAX_BEATS`, `CONTEXT_MAX`, `ME`, `OTHER`, `ACT_FEEL`
  (이미 있는 `PLAIN_LEVEL`, `V2_LEVELS`, `LEVELS`, `REACTIONS`, `FACE_MIN_P`, `CUE_MIN_P`, `FEELS`, `CUES`, `JOIN`, `SPLIT`은 그대로). 이름이 연기자의
  상수와 겹치면 지금 규칙(`chat_classify` 값은 그 이름 그대로)에 맞춘다.
- `judge_fixtures(out)`(기준 쓰기에서 부른다): 「기준 파일」 표의 세 가지.
  - 요청: `v4` 묶음과 `corpus` 묶음의 메시지 400개(씨앗 고정), 앞 대화 0~5개(그 대화의 실제 앞 메시지, `(말한 사람이 같은가, 글)`), 그리고 경계 글
    (빈 글, 이모지만, 문장 10개, 태그 든 글, 줄바꿈, 영어·일본어). 기준은 `classify_message`가 서버에 보내는 것 그대로: `sentences_of`,
    `v2_content(sentences[:MAX_BEATS], context[-CONTEXT_MAX:])`, `v4_grammar(min(len, MAX_BEATS))`, `12 + 8 * count`, `PROMPT_V4`. 문장이 없으면 `null`.
  - 답: `training/data/dialogues_relabel`·`dialogues_lang`의 메시지 600개의 판정을 `v4_text`로 답 글로 쓰고, 토큰으로 나눈다(씨앗 고정: 1~4글자 조각,
    줄바꿈은 따로 또는 붙여서). 로그 확률은 대부분 −0.01 근처, 일부 표정 조각은 `log(0.3)`~`log(0.7)`(확신이 임계값 앞뒤로 오게), 3분의 1은 토큰 없이(`null`).
    유해 표현 줄(`c,…`)이 붙은 것 30개, 숨긴 감정 30개 이상. 깨진 답 60개: 줄 수 부족·초과, 모르는 표정·의도, 세기 0·4·글자, 빈 글, 공백만, `hold`만,
    쉼표만, 토큰 조각의 합이 답과 다른 것. 기준은 `ask_v4`가 하는 것 그대로(`v4_parse` → `v4_probs` → `fp = round(p, 3)`, 확률 수가 모자라면 `fp` 없음)
    → `{**got, "source": "model", "format": "v4"}` → `to_line("me", text, label)`; `got`이 없으면 `"rule"`.
  - 끝까지: `v4` 묶음의 대화 20개. 줄마다 위와 같은 답(토큰 포함)을 만들고, `to_line`으로 줄을 만들어(걸러진 줄은 스튜디오처럼 뺀다) 두 계획을 낸다.
- 기준이 낡았는지 보는 소스 목록(`sources.json`)에 `pipeline/chat_classify.py`가 들어 있는지 확인하고 없으면 넣는다.

- [ ] **Step 1: 실패하는 시험:** `rules_data()`에 새 키가 있고 `FACES`·`ACTS`의 순서가 `chat_classify`와 같다; `judge_fixtures`를 작은 수로 `tmp_path`에 쓰면 세 파일이
  생기고, 아무 요청이나 하나 골라 `v2_content`·`v4_grammar`를 다시 부르면 같다; 답 기준에 `"rule"`, `blocked`, `sure`가 임계값 아래인 줄이 각각 있다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. `engine/scripts/fixtures.sh`와 `cd engine && cargo test` 통과. 걸린 시간과 크기 변화를 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine bundle: what the acting model is asked and how its answers are read are among the references`

---

### Task 2: 판정 요청과 답 읽기 (Rust `judge.rs`)

**Files:** Create `engine/core/src/judge.rs`, `engine/core/tests/judge.rs`; Modify `rules.rs`, `chat.rs`(`start_margin` 공개), `lib.rs`

**옮길 것 (`pipeline/chat_classify.py`):** `numbered`(94), `v2_content`(102), `v4_grammar`(299), `v4_parse`(276), `v4_probs`(311), `ask_v4`의 `fp` 붙이기(336~341),
`classify_message`의 v4 경로(문장 없음 → 없음, 370~375), `to_line`의 걸러짐(412)과 `to_line_v2`(440~467).

**Produces:**
```rust
pub struct JudgeRequest { pub system: String, pub user: String, pub grammar: String, pub max_tokens: u32, pub count: u32 }
/// What to ask the model about a message, or None when it has no sentence to judge (the word rules act it).
pub fn request(rules: &Rules, text: &str, context: &[(bool /* said by this message's sender */, String)]) -> Result<Option<JudgeRequest>, EngineError>;
pub struct Token { pub piece: String, pub logprob: f64 }
pub struct Judged { pub labels: Option<Labels> /* None: the answer could not be read: the word rules */, pub blocked: bool, pub category: String, pub severity: u32 }
/// The model's answer as the line's labels (chat_classify.ask_v4 + to_line).
pub fn read(rules: &Rules, text: &str, answer: &str, tokens: Option<&[Token]>) -> Result<Judged, EngineError>;
impl Chat { pub fn start_margin(&self) -> f64; }
```
`Labels`는 `line.rs`의 타입(`Chat::say`가 받는 것). `read`가 낸 `Labels`를 그대로 `say`에 넣을 수 있어야 한다. 걸러진 답이면 `blocked = true`이고 `labels`는 없음.

**주의:** 파이썬의 `len(text)`·조각 구간은 코드 포인트 기준이다. `str.isdigit()`, `str.split(",")`, `strip()`, `splitlines()`(여러 줄바꿈 문자), `round(p, 3)`,
`math.exp(sum(...))`의 `sum`. 로그 확률이 유한하지 않거나 조각의 합이 답과 다르면 파이썬이 내는 결과를 따르되(대개 `fp` 없음 또는 다른 값), 파이썬이 예외를
내는 입력은 오류로 돌린다. 글 길이에는 상한을 둔다(답 4,096자, 토큰 2,048개: 넘으면 오류).

- [ ] **Step 1: 실패하는 시험:** `judge_requests.json` 전부에서 요청이 같다(글은 정확히). `judge_answers.json` 전부에서 줄의 판정·걸러짐·분류가 같다(숫자 1e-12).
  `judge_chats`의 20개에서 `read` → `Chat::say`(도착 시각 없이) → 두 계획이 파일의 계획과 같다. Review Focus 1의 깨진 답들이 패닉 없이 끝난다.
  `start_margin`이 시험 묶음에서 1.1이다.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 비교한 경우 수를 찍고 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine core: what to ask the acting model of a message, and its answer read as the line's labels`

---

### Task 3: 연결 (Swift·Kotlin)

**Files:** Modify `engine/ffi/mobile/src/lib.rs`, `engine/ffi/mobile/tests/api.rs`, `engine/apple/AvatarEngine/Tests/AvatarEngineTests/RenderTests.swift`

**Produces (UniFFI):**
- `judgeRequest(bundle: AvatarBundle, text: String, context: [Said]) throws -> JudgeRequest?` — `Said { mine: Bool, text: String }`,
  `JudgeRequest { system, user, grammar, maxTokens: UInt32, count: UInt32 }`
- `judgeRead(bundle: AvatarBundle, text: String, answer: String, tokens: [JudgeToken]?) throws -> Judged` — `JudgeToken { piece: String, logprob: Double }`,
  `Judged { labelsJson: String?, blocked: Bool, category: String, severity: UInt32 }`. `labelsJson`은 `Chat.say`의 `labelsJson`으로 그대로 넣을 수 있다.
- `Chat.startMargin() -> Double`
- 오류 종류는 지금 규칙대로(`Refused`: 앱이 준 것이 받아들여지지 않음, `Engine`: 그 밖).

- [ ] **Step 1: 실패하는 시험:** Rust api 시험: 기준 답 하나로 `judgeRead` → `say(labelsJson)` → `plans` → 재생한 프레임이 배경만은 아님; 걸러진 답은 `blocked`;
  깨진 답은 `labelsJson` 없음; 너무 긴 답은 `Refused`. Swift 시험: 같은 흐름.
- [ ] **Step 2~4:** 구현, `cargo test`, `engine/scripts/build-ios.sh`, 시뮬레이터에서 Swift 패키지 시험, `engine/scripts/build-android.sh`와 `./gradlew assembleDebug`
  (Kotlin 연결이 생성되고 예제가 빌드되는지만).
- [ ] **Step 5: 커밋** — `Engine for the apps: a message's question for the acting model and its answer's labels from Swift and Kotlin`

---

### Task 4: 실제 모델의 답 기록 (맥)

**Files:** Create `tools/record_judge.py`, `engine/fixtures/judge_recorded.json`; Modify `pipeline/engine_bundle.py`(기록을 기준에 더하기), `engine/core/tests/judge.rs`

- `tools/record_judge.py`: 스튜디오가 쓰는 것과 같은 llama-server를 같은 인자로 띄우고(스튜디오가 서버를 어떻게 띄우는지 찾아 그대로: 모델 경로, 생각 끄기 등),
  메시지 60개(샘플 대화의 메시지 전부 + `dialogues_relabel`에서 씨앗 고정으로, 앞 대화 포함; 폰 실험의 21개 `build/spike-model-ios/cases.json`이 있으면 포함)를
  `chat_classify.ask_v4`와 같은 요청으로 묻고, 답 글·토큰 조각·로그 확률·걸린 시간을 `engine/fixtures/judge_recorded.json`에 쓴다:
  `{"model": 파일 이름과 크기, "server": 버전, "cases": [{"text", "context", "request": {system, user, grammar, max_tokens}, "answer", "tokens": [[piece, logprob]], "seconds"}]}`.
  서버는 스크립트가 끝낼 때 내린다. 모델 파일이나 서버가 없으면 무엇이 없는지 말하고 끝난다.
- 기준 쓰기: 기록의 답마다 파이썬의 줄(`to_line`)을 `judge_answers.json`과 같은 꼴로 `planner/judge_recorded_lines.json`에 쓴다. Rust 시험이 비교한다.
- 요청 글(`system`, `user`, `grammar`, `max_tokens`)이 엔진의 `judge::request`와 같은지도 시험한다.

- [ ] **Step 1:** 스크립트를 쓰고 이 맥에서 돌려 기록을 만든다(모델: `models/qwen-acting-v5-Q4_K_M.gguf`). 답 가운데 확신이 임계값 아래인 것, 숨긴 감정이 있는 것이
  몇 개인지 보고에 적는다(하나도 없으면 그런 답이 나오는 메시지를 더 넣는다).
- [ ] **Step 2~4:** 기준 쓰기와 Rust 시험(기록 60개의 판정이 파이썬과 같고, 요청이 엔진과 같다), 통과.
- [ ] **Step 5: 커밋** — `Engine: sixty answers of the acting model are recorded, and read by the engine as Python reads them`

---

### Task 5: Swift 패키지 `ActingModel` (llama.cpp로 생성)

**Files:** Create `engine/scripts/build-llama-apple.sh`, `engine/apple/ActingModel/Package.swift`, `Sources/ActingModel/ActingModel.swift`, `Tests/ActingModelTests/RecordedTests.swift`

- `build-llama-apple.sh`: llama.cpp를 커밋 `36a7391`로 받아(`engine/build/llama.cpp`, 커밋하지 않음) 그 저장소의 xcframework 빌드 스크립트로
  `llama.xcframework`를 만들고 `engine/apple/ActingModel/llama.xcframework`에 둔다(커밋하지 않음). 이미 있으면 다시 만들지 않는다. 폰 실험이 만든 것
  (`build/spike-model-ios/llama.cpp/build-apple/llama.xcframework`)이 같은 커밋이면 그것을 복사한다.
- 패키지: iOS 16+, macOS 13+. 타깃 `ActingModel`이 `llama.xcframework`(binary target)를 쓴다. `AvatarEngine`에는 기대지 않는다(요청은 글로 받는다).

**Produces:**
```swift
public struct Generated { public let text: String; public let tokens: [(piece: String, logprob: Double)]; public let seconds: Double }
public actor ActingModel {
    public init(path: URL, gpu: Bool = true) throws          // 모델 읽기 (부르는 쪽이 백그라운드에서)
    public func generate(system: String, user: String, grammar: String, maxTokens: Int) throws -> Generated
}
```
- 스튜디오의 llama-server와 같은 조건(작업 4의 스크립트가 서버를 띄운 인자와 요청을 본다): 모델의 채팅 틀에 지시문·입력, 답 자리 앞에 빈 생각 블록
  `<think>\n\n</think>\n\n`, 온도 0(가장 높은 것), 문법 강제, 최대 토큰, 끝 토큰에서 멈춤. 폰 실험 코드(`build/spike-model-ios/`의 Swift 파일)가 이 조건으로 서버와
  같은 답 21개를 냈다: 거기서 시작한다.
- 토큰의 로그 확률: llama-server가 `logprobs: true`로 주는 값과 같은 방식(llama.cpp `36a7391`의 서버 소스에서 그 값이 어떻게 계산되는지 — 문법 적용 전의 전체 어휘
  소프트맥스인지, 샘플러를 거친 뒤인지 — 를 읽고 그대로).
- 취소: 생성 중에 작업이 취소되면 토큰 사이에서 멈추고 `CancellationError`.
- 오류: 모델 파일 없음·읽기 실패·틀 적용 실패·문법 오류는 종류가 드러나는 Swift 오류. 오류 글에 입력 글을 싣지 않는다.

- [ ] **Step 1: 실패하는 시험 (macOS에서 `swift test`):** `RecordedTests`: 모델 파일(환경 변수 `ACTING_MODEL` 또는 `models/qwen-acting-v5-Q4_K_M.gguf`)이 없으면 건너뛰며 그렇게
  찍는다. 있으면 `engine/fixtures/judge_recorded.json`의 60개를 기록된 요청 그대로 생성해: 답 글이 기록과 같다; 토큰 조각을 이으면 답 글이다; 문장별 확신
  (각 줄의 표정·의도 구간에 걸친 로그 확률의 합의 지수, 시험 안에서 계산)이 기록의 것과 0.02 안이고 0.5의 같은 쪽이다. 걸린 시간의 평균·최대를 찍는다.
  취소 시험: 긴 `maxTokens`로 시작한 생성을 취소하면 1초 안에 `CancellationError`.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 다르면 어느 메시지의 어느 토큰부터 다른지 찍고 원인을 찾는다(기준을 넓히지 않는다). iOS용 빌드도 확인한다
  (`xcodebuild -scheme ActingModel -destination 'generic/platform=iOS' build`).
- [ ] **Step 5: 커밋** — `Acting model for Apple: a message's question is answered by the model on the device, as the studio's server answers it`

---

### Task 6: iOS 예제에서 모델로 판정해 연기

**Files:** Modify `engine/apple/Example/project.yml`, `Sources/*.swift`(판정 줄과 모델 상태를 새 파일 `Judge.swift`로)

- 모델: 빌드할 때 `../../../models/qwen-acting-v5-Q4_K_M.gguf`가 있으면 앱 리소스로 넣는다(없어도 빌드된다). 시작할 때 백그라운드에서 읽는다.
  상태: 없음 / 읽는 중 / 준비됨 / 실패(이유).
- 판정 줄(직렬): 보낸 메시지를 도착 순서대로 하나씩 처리한다.
  1. 모델이 준비됐으면 `judgeRequest` → (요청이 있으면) `model.generate` → `judgeRead`. 준비되지 않았거나 요청이 없거나 생성·읽기가 실패하면 규칙(판정 없음).
  2. 걸러졌으면: 목록의 그 메시지를 「가려진 메시지」로 바꾸고 `say`하지 않는다.
  3. 아니면 `at = max(arrived, now − (chat.startMargin() − 0.1))`로 `say(who, text, at, labelsJson)` → `plans(now)` → 갈아타기.
  앞 대화(`context`)는 이 대화에서 앞서 보낸 메시지(걸러진 것 포함), `mine`은 「이 메시지를 보낸 쪽이 한 말인가」.
- 새 대화를 열면(샘플, 체크박스, 「다시」) 진행 중이던 판정을 취소하고 줄을 비운다. 취소된 판정의 결과가 새 대화에 들어가지 않는다(대화마다 번호를 두고 확인).
- 화면: 상태줄 `모델 · 판정 N ms · 계획 N ms · 그리기 N ms (두 명)` / `규칙 · 계획 …`; 모델을 읽는 중이면 「모델 읽는 중」. 메시지 목록에는 보낸 즉시 뜨고,
  판정을 기다리는 동안은 흐리게. 「모델로」 스위치(모델이 준비됐을 때만 켤 수 있음, 기본 켬): 끄면 규칙만.
- 샘플: 스위치가 켜져 있으면 샘플의 줄을 2초 간격으로 보낸다(자동 시연과 같은 길). 꺼져 있으면 지금처럼 한꺼번에 계획.
- 로그(글은 싣지 않는다): 메시지마다 `judge N ms (tokens T, model|rule, blocked?) plan N ms (message #, at T s)`, 모델 읽기 `model loaded in N s` 또는 실패 이유.
- 자동 시연(`-autodemo`): 모델이 있으면 읽힐 때까지 기다린 뒤 시작한다. 샘플 줄들 뒤에 걸러지는 글 하나(예제 안의 상수, 욕설 한 줄)를 보내 연기되지 않는지 본다.

- [ ] **Step 1~3:** 구현, `engine/scripts/build-llama-apple.sh`, `engine/scripts/build-ios.sh`, `xcodegen`, 시뮬레이터 빌드(모델 포함).
- [ ] **Step 4:** 시뮬레이터에서 `-autodemo`: 로그에 모델 읽기, 메시지마다 판정(모델)·계획 시간, 걸러진 메시지의 `blocked`와 그 메시지에 `say`·계획이 없음, 30초 재계획,
  `autodemo done`, 오류 없음. 모델 없이 빌드한 것도 한 번(규칙으로 돈다). 실기기에서 볼 목록을 보고에 적는다.
- [ ] **Step 5: 커밋** — `Engine iOS example: a message is judged by the model on the device and acted by both avatars`

---

### Task 7: README, 가이드, 잰 숫자

**Files:** Modify `engine/README.md`, `docs/face-acting.md`(단계 표), `CLAUDE.md`는 고치지 않는다(조정자가 한다)

- 판정의 흐름과 API(Swift 코드 블록: `judgeRequest` → `ActingModel.generate` → `judgeRead` → `say`), 연기를 시작하는 시각의 규칙, 걸러진 메시지, 모델이 없을 때,
  llama.cpp 빌드와 모델 파일 넣는 법, 스튜디오의 서버와 같은 조건(빈 생각 블록), 토큰 확률.
- 검증과 숫자: 값 비교한 경우 수, 기록한 답 60개와 Swift 패키지의 일치, 맥과 시뮬레이터의 판정 시간, 앱 크기(모델 포함·제외), 폰 실험의 숫자(이전에 잰 것이라고 밝힘).
  이번에 폰에서 잰 숫자는 없다고 적는다.
- 알려진 한계: Android·웹 없음, 판정이 밀리면 줄 서서 늦어짐, 모델 배포, 메모리·발열 미측정, 듣는 쪽 반응 없음.
- [ ] 작성 → 명령·API 이름 확인 → `cargo test`·파이썬 시험 통과 확인 → 커밋 `Engine: how a message is judged by the model on an iPhone, and what was measured`
