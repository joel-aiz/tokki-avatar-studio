# judgment_sim

`docs/judgment-design.md` §6-2의 측정을 다시 하는 스크립트. 옆 저장소 `../tokki-models/acting`(평가셋·v5 답·얼굴 거리표)이 있어야 한다.

    llama-server -m ../tokki-models/output/qwen-acting-v5-Q4_K_M.gguf --reasoning off -c 4096 -np 1 -ngl 99 --port 8093
    .venv/bin/python tools/judgment_sim/record_alts.py http://127.0.0.1:8093 build/judgment_alts.json   # 약 6분
    .venv/bin/python tools/judgment_sim/analyze_alts.py build/judgment_alts.json

`whole_proto.py`는 §5 C1의 시제품(버리는 코드): 한 대사를 지금 연기 / 모션 탭의 모션 / 모션의 얼굴·머리 흐름을 덮은 것 세 줄로 그린다.

    .venv/bin/python tools/judgment_sim/whole_proto.py 어지러움 "머리가 핑 돌아…" dizzy build/proto_dizzy.png
