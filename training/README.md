# training/data — 엔진 시험용 대화

이 저장소는 연기 모델을 학습하지 않는다. 학습, 평가, 학습 데이터의 원본은 tokki-models 저장소의 `acting/` 에 있다.

여기 남은 세 폴더(`dialogues`, `dialogues_relabel`, `dialogues_lang`)는 그 대화의 사본이다. 엔진 기준 파일을 만드는
`pipeline/engine_bundle.py` 와 iOS 판정을 기록하는 `tools/record_judge.py` 가 여기서 대화를 뽑고, 엔진 테스트가 이 파일들의
해시를 확인한다. 그래서 파일을 바꾸면 엔진 기준 파일을 다시 만들어야 한다(`engine/scripts/fixtures.sh` → `cd engine && cargo test`).
학습 데이터를 고칠 때는 tokki-models 쪽을 고친다.
