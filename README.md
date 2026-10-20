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
| llama-server (`LLAMA_SERVER`도 없고 `PATH`에도 없을 때) | `llama.cpp/build/bin/llama-server` |
| 대사 모델 (`./studio.sh --writer`, `WRITER_MODEL`이 비었을 때) | `lora/models/qwen35-2b-base-Q4_K_M.gguf` |
| 연기 모델 규약 사본 (`tools/sync_model_contract.py`) | `acting/contract/` |

`.env.local`에 이 컴퓨터의 경로를 적는다.

```sh
MODEL_PATH=~/Workspace/tokki-models
```

- 비워 두면 이 저장소 옆의 `../tokki-models`를 쓴다.
- `.env.local`은 `./studio.sh`만 읽는다. 규약 사본을 갱신하는 `tools/sync_model_contract.py`는 셸의 `MODEL_PATH` 또는
  `--from`으로 위치를 받는다.

### 3. 연기 모델 받기

스튜디오의 연기 모델은 v6 3차의 단어 목록을 줄인 파일(`gemma4-e2b-acting-c3-Q6_K-p4-v66k.gguf`, 1.98 GB: 문장마다 몸짓도
고르고, 아픔·역겨움 표정을 낸다)이다. 단어 26만 개 중 한·영·일 대화에 쓰는 66,429개만 남겼고, 연기 판정은 줄이기 전 파일
(`gemma4-e2b-acting-c3-Q6_K-p4`, 3.2 GB)과 거의 같다(tokki-models `docs/shared-base-model.md` 12절). 이 저장소에는 없고
tokki-models 의 `shared/models/`에 있다(없으면 그 저장소에서 `ADAPTER=acting/adapters/gemma-c3 shared/scripts/merged_gguf.sh`
뒤에 `shared/scripts/trim_vocab.py write --keep shared/results/trim_vocab_keep_v66k.json`). 줄이기 전 파일과
2차(`gemma4-e2b-acting-c2-Q6_K-p4`)도 같은 방법으로 켤 수 있다.

```sh
./studio.sh --open --model=gemma4-e2b-acting-c3-Q6_K-p4-v66k
```

매번 켜려면 `.env.local`에 `ACTING_MODEL=gemma4-e2b-acting-c3-Q6_K-p4-v66k`를 적는다. 예전 모델 v5(`models/qwen-acting-v5-Q4_K_M.gguf`,
1.3 GB, Git LFS: `git lfs install && git lfs pull`)는 `--model=qwen-acting-v5-Q4_K_M`으로 켠다. 엔진·아이폰도 3차 모델로 판정한다(베이스와 연기 어댑터를 따로 넣는다: `engine/README.md`).
모델 변수 전체는 `docs/face-acting.md`의 "모델 켜기"에 있다.
