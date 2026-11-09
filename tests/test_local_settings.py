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
    for k in ("ANTHROPIC_API_KEY", "MOTION_AI", "MOTION_AI_MODEL", "MOTION_AI_EFFORT", "MOTION_AI_DAILY_USD"):
        monkeypatch.delenv(k, raising=False)
    s = local_settings.ai_settings()
    assert s["mode"] == "api" and not s["keySet"] and s["keyTail"] is None
    assert s["model"] == "claude-opus-5-5" and s["effort"] == "high" and s["dailyUsd"] == local_settings.DAILY_USD
    assert s["spentTodayUsd"] == 0 and isinstance(s["claudeFound"], bool)
    monkeypatch.setenv("MOTION_AI", "claude-code")
    monkeypatch.setenv("MOTION_AI_EFFORT", "max")
    monkeypatch.setenv("MOTION_AI_DAILY_USD", "2.5")
    s = local_settings.ai_settings()
    assert (s["mode"], s["effort"], s["dailyUsd"]) == ("claude-code", "max", 2.5)
    monkeypatch.setenv("MOTION_AI", "nonsense")
    monkeypatch.setenv("MOTION_AI_EFFORT", "huge")
    monkeypatch.setenv("MOTION_AI_DAILY_USD", "-1")
    s = local_settings.ai_settings()
    assert (s["mode"], s["effort"], s["dailyUsd"]) == ("api", "high", local_settings.DAILY_USD)
