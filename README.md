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

`MODEL_PATH`는 온디바이스 모델 프로젝트(`tokki_models`, 예전 `ondevice-model-test`)의 위치다. 다음을 여기서 찾는다.

| 쓰는 곳 | `MODEL_PATH` 아래 경로 |
|---|---|
| llama-server (`LLAMA_SERVER`도 없고 `PATH`에도 없을 때) | `llama.cpp/build/bin/llama-server` |
| 대사 모델 (`./studio.sh --writer`, `WRITER_MODEL`이 비었을 때) | `lora/models/qwen35-2b-base-Q4_K_M.gguf` |
| 학습 환경 (`training/`) | `trainenv/`, `llama.cpp/` |

`.env.local`에 이 컴퓨터의 경로를 적는다.

```sh
MODEL_PATH=~/Workspace/projects/tokki_models
```

- 비워 두면 이 저장소 옆의 `../tokki_models`를 쓴다.
- `.env.local`은 `./studio.sh`만 읽는다. 학습 스크립트(`training/build_gguf.sh`, `training/convert_v1.py`, `training/train.py`)를
  돌릴 때는 셸에서 `export MODEL_PATH=...`로 준다.

### 3. 연기 모델 받기

연기 모델(`models/qwen-acting-v5-Q4_K_M.gguf`, 1.3 GB)은 Git LFS로 들어 있다.

```sh
git lfs install && git lfs pull
./studio.sh --open --model=qwen-acting-v5-Q4_K_M
```

매번 켜려면 `.env.local`에 `ACTING_MODEL=models/qwen-acting-v5-Q4_K_M.gguf`를 적는다. 모델 변수 전체는
`docs/face-acting.md`의 "모델 켜기"에 있다.
