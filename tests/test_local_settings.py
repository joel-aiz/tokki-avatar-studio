import json
from pathlib import Path

import pytest

import local_settings


@pytest.fixture(autouse=True)
def no_usage_of_this_mac(tmp_path, monkeypatch):
    """The settings read a usage record of the test's own (motion_ai.spent_today), never build/'s."""
    monkeypatch.setenv("AVATAR_MOTION_AI_USAGE", str(tmp_path / "usage.jsonl"))


def test_writing_the_key_keeps_the_other_lines(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("# mine\nACTING_MODEL=a.gguf\nANTHROPIC_API_KEY=old\n")
    local_settings.write_env_value(env, "ANTHROPIC_API_KEY", "sk-ant-new-1234")
    assert env.read_text() == "# mine\nACTING_MODEL=a.gguf\nANTHROPIC_API_KEY=sk-ant-new-1234\n"


def test_a_new_key_goes_at_the_end_and_a_new_file_is_made(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("# mine\nACTING_MODEL=a.gguf")  # (no newline at the end)
    local_settings.write_env_value(env, "MOTION_AI", "claude-code")
    assert env.read_text() == "# mine\nACTING_MODEL=a.gguf\nMOTION_AI=claude-code\n"
    fresh = tmp_path / "new" / ".env.local"
    local_settings.write_env_value(fresh, "MOTION_AI", "api")
    assert fresh.read_text() == "MOTION_AI=api\n"


def test_a_value_on_two_lines_or_a_bad_name_is_refused(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n")
    for key, value in (("ANTHROPIC_API_KEY", "sk\nEVIL=1"), ("ANTHROPIC_API_KEY", "sk\r"), ("A B", "x"), ("", "x"),
                       ("ANTHROPIC_API_KEY", "sk EVIL=1"), ("ANTHROPIC_API_KEY", "sk EVIL=1"),
                       ("ANTHROPIC_API_KEY", "sk\x85EVIL=1"), ("ANTHROPIC_API_KEY", "sk\x0bEVIL=1"),
                       ("ANTHROPIC_API_KEY", "sk\x1eEVIL=1"), ("ANTHROPIC_API_KEY", "sk\0")):
        with pytest.raises(ValueError):
            local_settings.write_env_value(env, key, value)
    assert env.read_text() == "A=1\n"


def test_the_file_is_split_at_newlines_only(tmp_path):
    """A line holding a character str.splitlines() breaks at (U+2028, \\x85) stays one line, as ./studio.sh reads it."""
    env = tmp_path / ".env.local"
    env.write_bytes("A=x B=1\nC=y\x85D=2\rE=3\r\n".encode())
    assert local_settings.read_env(env) == {"A": "x B=1", "C": "y\x85D=2\rE=3"}
    local_settings.write_env_value(env, "C", "z")
    assert env.read_bytes().decode() == "A=x B=1\nC=z\r\n"
    local_settings.write_env_value(env, "B", "4")
    assert env.read_bytes().decode() == "A=x B=1\nC=z\r\nB=4\n"


def test_reading_the_file_as_studio_sh_does(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text('# c\nA=1\n  \nB=  " two "\nC=\'3\'\nEMPTY=\nnot a line\nSPACED = 4\nD=x=y\r\nH=~/m\n')
    assert local_settings.read_env(env) == {"A": "1", "B": " two ", "C": "3", "D": "x=y",
                                            "H": str(Path.home() / "m")}
    assert local_settings.read_env(tmp_path / "none") == {}


def test_the_settings_show_only_the_keys_tail(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    s = local_settings.ai_settings()
    assert s["keySet"] and s["keyTail"] == "abcd" and "secret" not in json.dumps(s)


@pytest.mark.parametrize("key", ["abcd", "ab", "12345678"])
def test_a_short_keys_tail_is_not_shown(monkeypatch, key):
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    s = local_settings.ai_settings()
    assert s["keySet"] and s["keyTail"] is None and key not in json.dumps(s)


def test_the_settings_and_their_defaults(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "MOTION_AI", "MOTION_AI_MODEL", "MOTION_AI_EFFORT"):
        monkeypatch.delenv(k, raising=False)
    s = local_settings.ai_settings()
    assert s["mode"] == "api" and not s["keySet"] and s["keyTail"] is None
    assert s["model"] == "claude-opus-5-5" and s["effort"] == "high"
    assert s["spentTodayUsd"] == 0 and isinstance(s["claudeFound"], bool)
    monkeypatch.setenv("MOTION_AI", "claude-code")
    monkeypatch.setenv("MOTION_AI_EFFORT", "max")
    s = local_settings.ai_settings()
    assert (s["mode"], s["effort"]) == ("claude-code", "max")
    monkeypatch.setenv("MOTION_AI", "nonsense")
    monkeypatch.setenv("MOTION_AI_EFFORT", "huge")
    s = local_settings.ai_settings()
    assert (s["mode"], s["effort"]) == ("api", "high")


def test_the_most_tokens_of_an_answer_is_a_setting(monkeypatch):
    """MOTION_AI_MAX_TOKENS (the settings' 「한 번에 쓸 최대 토큰」): 32000 unless set within MAX_TOKENS_RANGE. The answer
    streams, so the SDK's limit on a non-streamed answer's time does not hold the top: 128000, the model's own."""
    monkeypatch.delenv("MOTION_AI_MAX_TOKENS", raising=False)
    assert local_settings.max_tokens() == 32000 == local_settings.ai_settings()["maxTokens"]
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "20000")
    assert local_settings.max_tokens() == 20000 == local_settings.ai_settings()["maxTokens"]
    lo, hi = local_settings.MAX_TOKENS_RANGE
    assert (lo, hi) == (1000, 128000)
    for bad in ("abc", "0", str(lo - 1), str(hi + 1), "1.5e4", "-5", "nan"):
        monkeypatch.setenv("MOTION_AI_MAX_TOKENS", bad)
        assert local_settings.max_tokens() == 32000, bad


def test_max_tokens_takes_up_to_128000(monkeypatch):
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "128000")
    assert local_settings.max_tokens() == 128000
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "128001")
    assert local_settings.max_tokens() == 32000


def test_the_settings_have_no_daily_limit(monkeypatch):
    """A MOTION_AI_DAILY_USD left in someone's .env.local is read by nothing."""
    monkeypatch.setenv("MOTION_AI_DAILY_USD", "1")
    s = local_settings.ai_settings()
    assert "dailyUsd" not in s and not hasattr(local_settings, "daily_usd") and not hasattr(local_settings, "DAILY_USD")
    assert set(s) == {"mode", "keySet", "keyTail", "claudeFound", "model", "effort", "maxTokens", "spentTodayUsd",
                      "spentTotalUsd"}


def test_the_settings_show_the_spending_of_all_days_too(monkeypatch, tmp_path):
    """Today's and every day's spending through the API (Claude Code's runs are the user's own plan: not counted)."""
    from datetime import date, timedelta
    path = tmp_path / "usage.jsonl"
    rows = [{"date": (date.today() - timedelta(days=3)).isoformat(), "mode": "api", "costUsd": 50.0},
            {"date": date.today().isoformat(), "mode": "api", "costUsd": 1.25},
            {"date": date.today().isoformat(), "mode": "claude-code", "costUsd": 9.0},
            {"date": date.today().isoformat(), "mode": "api", "costUsd": "x"}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    monkeypatch.setenv("AVATAR_MOTION_AI_USAGE", str(path))
    s = local_settings.ai_settings()
    assert s["spentTodayUsd"] == pytest.approx(1.25) and s["spentTotalUsd"] == pytest.approx(51.25)
