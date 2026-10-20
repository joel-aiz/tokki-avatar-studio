# 엔진·아이폰 연기 3차 모델(v6) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 엔진과 아이폰 예제가 스튜디오와 같은 v6 판정(베이스 + 연기 3차 어댑터)을 낸다.

**Architecture:** 파이썬(`pipeline/chat_classify.py`)이 기준이다. `engine_bundle.py` 가 v6 사례를 만들고 Rust core 가 같은 값을 내는지
cargo test 로 본다. FFI 는 형식과 단독 답을 받는다. Swift 러너는 LoRA 어댑터를 얹는다.

**Spec:** `docs/superpowers/specs/2026-10-20-engine-acting-v6-design.md`

## Global Constraints

- 파이썬과 값이 같아야 한다: 요청(system, user, grammar, max_tokens, count), 읽은 판정(beats, hidden, category, severity)
- v4 는 그대로 동작한다(기존 fixture 와 녹화가 그대로 통과)
- 에러 메시지에 사용자 글을 넣지 않는다
- 모델 파일은 git 에 넣지 않는다

## Review Focus

1. v6 줄의 몸짓 자리에 행동(act) 이름이 오거나, 몸짓이 둘이거나, `hold` 와 순서가 바뀐 답: 파이썬처럼 버리거나 읽는다
2. `CUE_ALLOW` 밖 몸짓(wink, hop)과 `CUE_SKIP_FACES`(love+chest, angry+fist): 연기자에게 `none`
3. 단독으로 다시 읽은 문장의 몸짓은 단독 답의 것이다(파이썬 `by_itself`)
4. 어댑터 파일이 없거나 베이스와 맞지 않을 때 러너는 에러를 내고 앱은 단어 규칙으로 간다
5. v4 요청으로 v6 답을 읽거나 그 반대: 읽을 수 없는 줄은 버린다(형식은 앱이 고정하므로 섞이지 않게 API 로 막는다)

---

### Task 1: 묶음과 v6 fixture (파이썬)

**Files:** `pipeline/engine_bundle.py`, `tests/test_engine_bundle.py`

- 묶음에 `PROMPT_V6`, `CUE_ALLOW`, `CUE_SKIP_FACES` 를 더한다. `CUE_MIN_P_V6` 가 None 이 아니면 묶음을 만들지 않는다(엔진에 문턱이 없다).
- `_judge_request(text, context, fmt)`, `_read_answer(..., fmt)`: v6 는 `PROMPT_V6`, `v6_grammar`, `12 + 11 * n`, `v6_parse`, `v6_probs` 의 fp.
- 사례마다 `"format"`. requests: 모든 메시지를 v4·v6 로. answers: v6 사례(몸짓을 섞은 답, 허용 밖·얼굴에 걸리는 몸짓, 깨진 몸짓 줄).
  chats: 절반을 v6 로. alone: v6 사례 둘.
- 테스트: 묶음에 세 값이 있다, v6 사례가 있고 그 줄에 몸짓이 실린다.

### Task 2: Rust core v6

**Files:** `engine/core/src/judge.rs`, `engine/core/src/rules.rs`, `engine/core/tests/judge.rs`

- `pub enum Format { V4, V6 }`. `request`, `read`, `alone_request`, `read_with_alone` 가 `format` 을 받는다.
- 문법 `cue?`, 프롬프트, 토큰 예산, `parse_lines(cues)`, `kept_cue`.
- 규칙 검사: `CUE_ALLOW` 와 `CUE_SKIP_FACES` 의 몸짓이 `CUE_TAGS` 에 있고, 얼굴이 `FACES` 에 있다.
- 테스트는 사례의 `format` 으로 부른다.

### Task 3: FFI 와 바인딩

**Files:** `engine/ffi/mobile/src/lib.rs`, `engine/ffi/mobile/tests/api.rs`, Swift·Kotlin 바인딩

- `enum JudgeFormat { v4, v6 }`. `judgeRequest(bundle, format, text, context)`, `judgeAloneRequest(bundle, format, text, context, answer, tokens)`,
  `judgeRead(bundle, format, text, answer, tokens, alone)`; `alone` 은 `JudgeAnswer { answer, tokens }?`.
- api 테스트: v6 요청, 몸짓이 labelsJson 에 실린다, 단독 답이 문장을 바꾼다.

### Task 4: v6 녹화

**Files:** `tools/record_judge.py`, `engine/fixtures/judge_recorded_v6.json`, `pipeline/engine_bundle.py`(recorded_cases), `engine/core/tests/judge.rs`

- `--format v6 --model BASE --lora ADAPTER`: `llama-server -m BASE --lora ADAPTER` 에 `ask_v6` 과 같은 요청(top_logprobs 없이, 결과 같음).
- 같은 60개. recorded_lines 에 v6 를 더해 cargo test 가 읽는다.

### Task 5: Swift 러너 어댑터

**Files:** `engine/apple/ActingModel/Sources/ActingModel/ActingModel.swift`, `Tests/ActingModelTests/RecordedTests.swift`

- `init(path:adapters:gpu:)`, `generate(..., adapterScales:)`. 어댑터를 읽지 못하면 `ActingModelError.adapterInvalid`.
- RecordedTests: v6 녹화를 베이스 + 어댑터로 Mac 에서 같은 답.

### Task 6: 아이폰 예제

**Files:** `engine/apple/Example/project.yml`, `Sources/Judge.swift`, `Sources/Measure.swift`, `Sources/Stage.swift`

- 빌드가 베이스와 어댑터를 tokki-models `shared/models/` 에서 복사한다(`ACTING_BASE_FILE`, `ACTING_ADAPTER_FILE`).
- 판정은 v6, 단독 다시 묻기. 측정은 v6 녹화로.
- 시뮬레이터 빌드와 실행으로 흐름 확인.

### Task 7: 문서와 실기기 측정

**Files:** `docs/engine-app-guide.md`, `engine/README.md`, `docs/face-acting.md`

- 바뀐 API 와 앱이 할 일, 모델 파일 두 개.
- 실기기 측정은 기기가 연결돼 있으면 한다. 아니면 사용자가 「측정」을 누르고 결과 파일을 넘겨준다.
