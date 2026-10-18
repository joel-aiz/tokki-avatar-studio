# 연기 판정 개선 실행 계획

**Spec:** `docs/superpowers/specs/2026-10-19-acting-judgment-design.md`

**브랜치:** avatar-studio `feature/acting-judgment` (`feature/acting-v6` 에서), tokki-models `feature/acting-c3` (`feature/shared-base`
에서, 7단계부터).

## 공통 규칙

- 모델 서버: `/opt/homebrew/bin/llama-server -m <gguf> --reasoning off -c 4096 -np 2 -ngl 99 --port 8093`. 평가가 끝나면 끈다.
- 테스트: 고친 곳의 pytest 파일과 `cd engine && cargo test -q` 를 그때그때, 단계 끝에 `engine/scripts/fixtures.sh` 와 전체 pytest.
- 연기 규칙(`pipeline/acting.py`)을 바꾸면 Rust(`engine/core/src/actor`, `feeling.rs`)도 같이 바꾸고 fixtures 를 다시 만든다.
- 커밋 제목은 영어 문장(이 저장소의 방식), tokki-models 는 한국어.
- 평가 정답은 고친 쪽에 맞춰 바꾸지 않는다. 정답이 틀렸으면 이유를 기록하고 고친다.

## Task 1: 판정 평가 도구와 평가셋

**Files:** `tools/judge_eval.py`, `catalog/judge_eval/interjections.jsonl`, `catalog/judge_eval/context.jsonl`,
`tests/test_judge_eval.py`

- 감탄사 평가셋: 한국어 70 안팎, 영어·일본어 15 안팎. `ok_faces`, `body`, `held_out`.
- 앞 대화 평가셋: eval_v4 에서 감정이 드러난 대사 약 100개 × 앞 대화 4종. 고르는 기준과 앞 대화 문장은 스크립트로 만들고 결과를 파일로 고정.
- 도구: 판정(모델 또는 규칙)과 `acting.perform` 결과를 모아 점수표(JSON, 사람이 읽는 요약)를 낸다. `--policy` 로 판정 방식을 고른다.
- 시험: 모델 없이 도는 부분(평가셋 읽기, 점수 계산, 가까운 표정 판정)을 pytest 로.

## Task 2: 기준선

지금(gemma-c2, 정책 없음)으로 세 평가셋과 몸짓 수를 재고 `docs/acting-judgment.md` 에 남긴다. 같은 평가를 두 번 돌려 결과가 같은지 본다.

## Task 3: 감탄사 사전

**Files:** `catalog/interjections.json`, `pipeline/chat_classify.py`, `pipeline/acting.py`, `pipeline/engine_bundle.py`,
`engine/core/src/rules.rs`, `engine/core/src/judge.rs`, `engine/core/src/feeling.rs`, 시험 파일들

- 정규화(문장부호, 반복 글자, 물결, 말줄임 걷기)와 사전 찾기. Python 과 Rust 가 같은 시험 예시로 맞는다.
- 판정: 모델 답의 감탄사 문장 줄을 사전 값으로, 모두 감탄사면 묻지 않는다(엔진: `request` 가 None).
- 단어 규칙: 감탄사 문장은 사전 값으로.
- 평가: 감탄사 평가셋(사전 밖 변형 포함), 실제 대화가 나빠지지 않는지.

## Task 4: 짧은 놀람의 팔 동작

**Files:** `pipeline/acting.py`, `engine/core/src/actor/speaking.rs`, `tests/test_acting.py`

- 감정 모션 전체가 팔올림(놀람)이면 세기 1.0 에서만. 시험: "엥?"(2단계)은 팔을 들지 않고 "뭐?!"(3단계)는 든다.

## Task 5: 레시피 몸짓

**Files:** `catalog/recipes.json`, `tests/test_acting.py`, `docs/face-acting.md`

- 화남 `gesture`(주먹), 애정 `gesture`(가슴에 손), 기쁨 `gesture`(깡충)를 뺀다. 감정 모션 전체(`motion`)는 둔다.
- 시험: 화남 0.7 질문에 주먹이 없고, 감동·감사의 가슴에 손은 그대로.

## Task 6: 앞 대화 정책

**Files:** `pipeline/chat_classify.py`, `engine/core/src/judge.rs`, `tests/test_chat_classify*.py`

- 앞 대화가 있으면 단독 판정도 동시에 묻고 고른다. 기준값은 앞 대화 평가셋(뒤집힘 ↓)과 실제 대화(정확도 유지)로 정한다.
- 엔진: 두 판정을 받아 고르는 함수와 시험.
- 시간: 메시지당 판정 시간이 30% 넘게 늘면 다른 방법을 찾는다.

## Task 7: 아픔·역겨움 표정

**Files:** `pipeline/expressions.py`, `pipeline/motions.py`, `pipeline/build.py`, `pipeline/rig_pose.py`, `catalog/recipes.json`,
`pipeline/acting.py`(라벨), 엔진 규칙, 리그 조각

- 기존 채널(눈썹, 눈꺼풀, 입 모양: 찡그림·한쪽 입꼬리·혀)로 두 표정을 그린다. 얼굴 1~4 에서 그림을 확인한다.
- 레시피와 라벨. 학습 전에는 모델이 내지 않으므로 사전·단어 규칙에서만 쓴다.

## Task 8: 모델 규약 v7 과 3차 학습 데이터 (tokki-models)

**Files:** `acting/contract/spec.json`(v7), `acting/contract/contract.py`, `acting/contract/vectors_v7.jsonl`,
`acting/data/dialogues_c3/*.jsonl`, `acting/scripts/build_data.py`

- v7 = v6 + 표정 pain, disgust. 프롬프트·문법·읽기·시험 예시.
- 데이터: 새 표정 대화, 감탄사 대화, 앞 대화 바꿔 붙이기(정답은 Task 6 정책의 판정), 따라 하기·엉뚱한 전환 대화.
- 학습 전 확인: 데이터 검증(`validate.py`), 평가 대화와 겹침 없음.

## Task 9: 3차 학습과 판정

- 학습(gemma-c3, 약 3시간 40분), GGUF, 연기 지표 25개, 짝 비교, 판정 평가셋, 몸짓 평가가 필요한 새 몸짓 조합 확인.
- 기준을 못 넘으면 원인을 보고 데이터를 고쳐 한 번 더 할지 판단한다.

## Task 10: 스튜디오와 엔진에 넣기, 반복 평가

- 스튜디오가 v7 모델을 쓰게(파일 이름으로 형식 고르기), 사전의 아픔·역겨움을 새 표정으로.
- 전체 평가를 두 번 돌려 같은지, 고칠 것이 남았는지 본다. 남으면 3~7 로 돌아간다.
- 전체 pytest, cargo test, fixtures, 문서.
