# 엔진·아이폰을 연기 3차 모델(v6)로 옮기기 설계 (2026-10-20)

## 목표

아이폰 예제가 스튜디오와 같은 연기 모델(Gemma 4 E2B, 연기 3차 `gemma-c3`, 단어 목록 66,429개)로 메시지를 판정하고, 같은 글에
스튜디오와 같은 연기를 낸다. 지금 엔진과 아이폰은 v5(Qwen, 형식 v4)만 판정한다.

**완료 기준.**
- 엔진의 v6 요청과 답 읽기가 파이썬(`pipeline/chat_classify.py`)과 값이 같다(fixture 비교, cargo test).
- 녹화한 실제 답 60개를 Swift 러너가 서버와 같은 토큰으로 낸다(`ActingModel` 테스트, Mac).
- 아이폰 실기기에서 「측정」이 돈다: 메시지당 판정 시간, 메모리, 서버 답과 같은 비율을 v5 기록과 나란히 남긴다.
- 기존 테스트(pytest, cargo test)가 모두 통과한다.

## 정한 것

### 1. 앱의 모델 구성: 베이스 + 연기 어댑터

번역도 기기에서 돌린다(사용자가 정함, 2026-10-20). 번역은 어댑터를 모두 끈 베이스로 하므로, 연기를 합친 파일(1.98 GB)을 쓰면 번역용
베이스를 따로 가져야 한다(약 4 GB). 그래서 앱은 다음 두 파일을 갖는다. 늘어나는 용량은 사용자가 허용했다.

| 파일 | 크기 | 출처 |
|---|---|---|
| `gemma4-e2b-Q6_K-p4-v66k.gguf` | 1.99 GB | tokki-models `shared/models/` (베이스, 단어 목록 줄인 것) |
| `acting-gemma-c3e2-f16.gguf` | 48.3 MB | tokki-models `shared/models/` (연기 3차 어댑터) |

분류 어댑터(48.3 MB)는 앱이 분류를 쓸 때 더한다. 이번 범위가 아니다.

- 어댑터를 얹은 베이스와 합친 파일의 판정은 같은 문장 짝 비교에서 차이가 없었다(tokki-models `shared/results/paired_gemma-acting-c3-merged_vs_c3e2.json`).
  단어 목록을 줄인 베이스 + 어댑터 조합은 이번에 스튜디오 서버(`llama-server --lora`)로 한 번 더 확인한다.
- 모델 파일은 git 에 넣지 않는다(2 GB). Xcode 빌드가 tokki-models 의 `shared/models/` 에서 앱에 복사한다(지금 v5 를 복사하는 것과 같은
  방식, 경로는 환경 변수로 바꿀 수 있다). 파일이 없으면 지금처럼 단어 규칙으로 판정한다.

### 2. 엔진 core: 형식을 요청과 읽기에 준다

형식(v4, v6)은 묶음이 아니라 모델이 정한다. 그래서 `judge::request`, `judge::read`, `judge::alone_request`, `judge::read_with_alone`
가 형식(`JudgeFormat::V4 | V6`)을 받는다. v4 는 그대로 남는다(스튜디오가 v5 를 아직 켤 수 있다).

v6 는 v4 줄 뒤에 모델의 몸짓이 붙는다: `<face>[,<act>],<lv>[,<cue>][,hold]`.
- 요청: 지시문 `PROMPT_V6`, 문법은 v4 문법에 `cue?`, 최대 토큰 `12 + 11 * 문장 수`(파이썬 `ask_v6`).
- 읽기: 수준 뒤의 `,<cue>` 를 몸짓으로 읽는다(`parse_lines(cues=True)`). 확신 `fp` 는 v4 와 같게 표정+의도 토큰으로 잰다.
- 연기자가 쓰는 몸짓은 `kept_cue` 와 같다: `CUE_ALLOW` 밖이거나 `CUE_SKIP_FACES` 에 걸리면 `none`. 확신 문턱은 없다(`CUE_MIN_P_V6 = None`).
- 묶음에 `PROMPT_V6`, `CUE_ALLOW`, `CUE_SKIP_FACES` 를 더한다(`pipeline/engine_bundle.py`).
- 파이썬의 `lv_mean`, `face_p`, `cue_p` 는 연기에 쓰이지 않으므로 엔진은 계산하지 않는다. 그래서 `top_logprobs` 도 필요 없다.

검증은 지금 v4 와 같다: `engine_bundle.py` 가 v6 요청·답·대화 사례를 만들고, cargo test 가 엔진 결과를 파이썬 결과와 비교한다.

### 3. 앞 대화 정책을 FFI 와 Swift 에

스튜디오는 앞 대화를 본 판정이 확신하지 못한 문장(`TALK_UNSURE` 0.5 미만)을 단독으로 다시 묻고, 단독 판정이 0.9 이상 확신하며 표정이
멀 때만 그것을 쓴다(`ALONE_SURE`). 스튜디오의 3차 결과(앞 대화 뒤 뒤집힘 2.4%)는 이 정책을 켠 값이다. 앱도 같은 연기를 내야 하므로 넣는다.

- FFI: `judgeAloneRequest(bundle, format, text, context, answer, tokens)`, `judgeReadWithAlone(...)` 를 더하고, 기존 두 함수에
  `format` 을 더한다. Swift·Kotlin 바인딩이 함께 바뀐다(Android 는 모델을 돌리지 않으므로 바인딩만).
- Swift 예제 `Judge.swift`: 첫 답을 읽기 전에 단독 요청이 있으면 한 번 더 묻고, 두 답을 함께 읽는다.

### 4. Swift 러너 `ActingModel`: 어댑터 얹기

- `ActingModel(path:adapters:gpu:)`: 베이스와 어댑터 파일들을 읽는다(`llama_adapter_lora_init`).
- `generate(..., adapterScales:)`: 요청마다 어댑터 세기를 정한다(`llama_set_adapters_lora`). 연기 판정은 연기 어댑터 1.0. 번역을 붙일 때
  모두 0 으로 부른다. 러너는 요청마다 KV 를 비우므로(`llama_memory_clear`) 앞 요청의 어댑터 계산이 섞이지 않는다.
- 녹화(`tools/record_judge.py`)에 `--format v6` 을 더한다: 베이스 + 어댑터 서버에 `ask_v6` 과 같은 요청을 보내고 답과 토큰 확률을
  `engine/fixtures/judge_recorded_v6.json` 에 남긴다. `ActingModel` 테스트가 Mac 에서 같은 답을 내는지 본다.

### 5. 아이폰 측정

「측정」(`Measure.swift`)을 v6 녹화로 돌린다. v5 기록 옆에 남길 것:
- 모델 읽는 시간, 메모리 최고치
- 메시지당 판정 시간(평균, p90), 단독으로 다시 묻는 메시지의 비율
- 서버 답과 같은 메시지 비율

메모리가 모자라 읽지 못하거나 판정이 v5 의 두 배를 넘으면 거기서 멈추고 보고한다. 그때는 어댑터를 합친 파일, 본체 양자화 낮추기
(Q5 는 분류 기준을 넘지 못했다)를 다시 따진다.

## 하지 않는 것

- 분류·번역을 앱에서 돌리기(러너가 어댑터 세기를 받게 만드는 데까지만 한다)
- 스튜디오 기본 형식 바꾸기(이미 v6)
- Android 에서 모델 돌리기
