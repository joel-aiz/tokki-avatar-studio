# avatar-studio

아바타 리깅·모션·액팅 스튜디오. 실행은 `./studio.sh --open`, 작업 규칙은 `CLAUDE.md`, 앱 엔진은 `engine/README.md`.

## 처음 설정

### 1. `.env.local` 만들기

이 컴퓨터의 설정은 `.env.local`에 적는다(커밋하지 않음). 틀을 복사해서 채운다.

```sh
cp .env.sample .env.local
```

변수마다의 뜻과 기본값은 `.env.sample`의 주석에 있다. 환경 변수로 준 값이 `.env.local`보다 먼저다.

### 2. 모델 경로 `MODEL_PATH` 설정

`MODEL_PATH`는 온디바이스 모델 프로젝트(`tokki-models`, 예전 `ondevice-model-test`)의 위치다. 연기 모델의 학습과 평가도 그 저장소의 `acting/` 에서 한다. 이 저장소는 다음을 여기서 찾는다.

| 쓰는 곳 | `MODEL_PATH` 아래 경로 |
|---|---|
| 모델 파일 (스튜디오, 패키지, 기록, iOS 예제, Swift 테스트) | `output/` |
| llama-server (`LLAMA_SERVER`도 없고 `PATH`에도 없을 때) | `llama.cpp/build/bin/llama-server` |
| 연기 모델 규약 사본 (`tools/sync_model_contract.py`) | `acting/contract/` |

`.env.local`에 이 컴퓨터의 경로를 적는다.

```sh
MODEL_PATH=~/Workspace/tokki-models
```

- 비워 두면 이 저장소 옆의 `../tokki-models`를 쓴다.
- `.env.local`은 `./studio.sh`, iOS 예제의 빌드 스크립트와 Swift 테스트(`MODEL_PATH`와 모델 파일 경로 `ACTING_BASE_FILE`, `ACTING_ADAPTER_FILE`, `ACTING_MODEL_FILE`만)가 읽는다. 규약 사본을 갱신하는 `tools/sync_model_contract.py`는 셸의 `MODEL_PATH` 또는
  `--from`으로 위치를 받는다.

### 3. 연기 모델 받기

스튜디오의 연기 모델은 v6 3차다(문장마다 몸짓도 고르고, 아픔·역겨움 표정을 낸다). Gemma 4 E2B 베이스
`gemma4-e2b-Q6_K-p4-v82k.gguf`(2.09 GB)에 연기 어댑터 `acting-gemma-c3e2-f16.gguf`(48 MB)를 얹어 띄운다. 아이폰도
같은 두 파일을 쓴다(번역은 같은 베이스에서 어댑터를 끄고 돈다). 모델 파일은 이 저장소에 없다. 앱과 스튜디오가 쓰는 모델은
tokki-models의 `output/`에 Git LFS로 모여 있다(`output/README.md`). tokki-models를 이 저장소 옆에 받고 거기서 받는다:
`cd ../tokki-models && git lfs install && git lfs pull`. 스튜디오는 `$MODEL_PATH/output/`(베이스)과 `$MODEL_PATH/output/lora/`(어댑터)를
먼저 찾는다.
베이스는 단어 26만 개 중 한·영·일 대화와 베트남어·중국어(간체)·스페인어 번역에 쓰는 81,861개만 남긴 것이다. 번역 언어를 더하기 전의
66,429개짜리(`v66k`)에 15,432개를 더한 것이라 연기 판정은 그때와 줄마다 같다(`docs/acting-judgment.md`).

```sh
./studio.sh --open --model=gemma4-e2b-Q6_K-p4-v82k --adapter=acting-gemma-c3e2-f16
```

매번 켜려면 `.env.local`에 `ACTING_MODEL=gemma4-e2b-Q6_K-p4-v82k`와 `ACTING_ADAPTER=acting-gemma-c3e2-f16`을 적는다.
어댑터를 합친 파일(`gemma4-e2b-acting-c3-Q6_K-p4-v66k.gguf`, 판정이 같다), 줄이기 전 파일, 2차는 tokki-models 의 `base/models/`에
있고(`MODEL_PATH`) `--model=` 하나로 켠다. 예전 모델 v5(`qwen-acting-v5-Q4_K_M.gguf`, 1.3 GB)는 2026-11-30 에 tokki-models 에서
지웠다(그 저장소의 git 이력에 있다). 녹화 답 테스트(`RecordedTests.swift`의 v5)는 그 파일이 없으면 건너뛴다. 대사 모델(`--writer`)은 `WRITER_MODEL`에 GGUF 경로를 적어야 켜진다.
모델 변수 전체는 `docs/face-acting.md`의 "모델 켜기"에 있다.

#### tokki-models 에서 읽는 것

스튜디오와 그 도구는 tokki-models(`MODEL_PATH`, 기본 `../tokki-models`)의 아래 경로를 읽는다. tokki-models 에서 이 경로가 바뀌면
여기와 그 코드를 맞춘다.

| tokki-models 경로 | 읽는 곳 |
|---|---|
| `output/gemma4-e2b-Q6_K-p4-v82k.gguf`(베이스), `output/lora/acting-gemma-c3e2-f16.gguf`(연기), `output/lora/reaction-gemma-emoji-v5-f16.gguf`(반응 이모지) | `studio.sh`의 `find_gguf`(`output/`, `output/lora/`, `build/models/`, `base/models/` 순서), `tools/engine_package.py`, `RecordedTests.swift` |
| `base/models/` | `studio.sh`의 마지막 대체 위치(어댑터를 합친 파일, 줄이기 전 베이스 등 작업 파일) |
| `acting/contract/` | `tools/sync_model_contract.py`(입출력 규약) |
| `acting/data/eval_v4/` | `tools/judge_eval.py`, `judge_fallback.py`(연기 평가 대화) |
| `acting/data/face_distance.json`, `acting/results/v5/` | `tools/judgment_sim` |

크기·sha256 은 tokki-models 의 `output/manifest.json` 이 기준이다(어댑터는 `lora/<이름>`). 2026-11-30 에 tokki-models 가
`shared/` 를 `base/` 로, 어댑터를 `output/` 에서 `output/lora/` 로 옮겼다.
