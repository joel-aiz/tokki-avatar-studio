"""tools/record_judge.py: the models it records are tokki-models' output/ (MODEL_PATH, else the folder next to this
repository), as the app and the studio use them."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import record_judge  # noqa: E402


def test_the_recorded_models_come_from_tokki_models_output(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path))
    try:
        importlib.reload(record_judge)
        out = tmp_path / "output"
        assert (record_judge.MODEL, record_judge.BASE_V6, record_judge.ADAPTER_V6) == (
            out / "qwen-acting-v5-Q4_K_M.gguf", out / "gemma4-e2b-Q6_K-p4-v82k.gguf", out / "acting-gemma-c3e2-f16.gguf")
    finally:
        monkeypatch.delenv("MODEL_PATH", raising=False)
        importlib.reload(record_judge)
    assert record_judge.MODEL == ROOT.parent / "tokki-models" / "output" / "qwen-acting-v5-Q4_K_M.gguf"
