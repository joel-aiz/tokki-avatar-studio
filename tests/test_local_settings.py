import json
import os
import subprocess
from pathlib import Path

import pytest

import local_settings


@pytest.fixture(autouse=True)
def no_usage_of_this_mac(tmp_path, monkeypatch):
    """The settings read a usage record of the test's own (motion_ai.spent_today), never build/'s."""
    monkeypatch.setenv("AVATAR_MOTION_AI_USAGE", str(tmp_path / "usage.jsonl"))


@pytest.fixture(autouse=True)
def forget_where_claude_was_found():
    """claude_path keeps the first place it found for the process: a test never meets what another found."""
    local_settings._reset_claude_cache()
    yield
    local_settings._reset_claude_cache()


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


# --- 「이 맥의 Claude Code」: Finder에서 연 앱은 터미널의 PATH를 받지 않는다 ---


def _executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def bare_mac(tmp_path, monkeypatch):
    """A Mac as an app opened from Finder sees it: an empty PATH, a home of the test's own (nothing installed), and a
    login shell that finds nothing. Returns (home, the login shell's calls)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "")
    # (only the places under the home: a claude of this Mac in /opt/homebrew/bin or /usr/local/bin changes no test)
    monkeypatch.setattr(local_settings, "CLAUDE_PLACES", tuple(p for p in local_settings.CLAUDE_PLACES
                                                               if p.startswith("~")))
    calls = []

    def shell(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
    monkeypatch.setattr(local_settings.subprocess, "run", shell)
    return home, calls


def test_claude_is_found_in_a_usual_place_when_the_path_lacks_it(bare_mac):
    home, calls = bare_mac
    claude = _executable(home / ".claude" / "local" / "claude")
    assert local_settings.claude_path() == claude
    assert calls == []  # (the login shell is the last resort: not started when a usual place has it)


def test_the_usual_places_are_these_in_this_order():
    assert local_settings.CLAUDE_PLACES == (
        "~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude",
        "~/.nvm/versions/node/*/bin/claude", "~/.npm-global/bin/claude", "~/.volta/bin/claude")


@pytest.mark.parametrize("place", [".local/bin", ".claude/local", ".nvm/versions/node/v20.11.1/bin", ".npm-global/bin",
                                   ".volta/bin"])
def test_claude_is_found_in_each_usual_place(bare_mac, place):
    home, calls = bare_mac
    claude = _executable(home / place / "claude")
    assert local_settings.claude_path() == claude and calls == []


def test_an_earlier_usual_place_wins_over_a_later_one(bare_mac):
    home, _ = bare_mac
    for place in (".volta/bin", ".npm-global/bin", ".nvm/versions/node/v20.11.1/bin", ".claude/local", ".local/bin"):
        claude = _executable(home / place / "claude")  # (made from the last place to the first)
        local_settings._reset_claude_cache()
        assert local_settings.claude_path() == claude, place


def test_the_path_comes_first_then_the_usual_places_in_order(bare_mac, tmp_path, monkeypatch):
    home, _ = bare_mac
    _executable(home / ".claude" / "local" / "claude")
    local_bin = _executable(home / ".local" / "bin" / "claude")
    assert local_settings.claude_path() == local_bin  # ~/.local/bin before ~/.claude/local
    local_settings._reset_claude_cache()
    monkeypatch.setenv("PATH", str(tmp_path / "on_path"))
    on_path = _executable(tmp_path / "on_path" / "claude")
    assert local_settings.claude_path() == on_path


def test_a_usual_place_that_is_not_an_executable_file_is_skipped(bare_mac):
    home, _ = bare_mac
    (home / ".local" / "bin" / "claude").mkdir(parents=True)  # (a folder)
    plain = home / ".claude" / "local" / "claude"
    plain.parent.mkdir(parents=True)
    plain.write_text("not executable")
    plain.chmod(0o644)
    assert local_settings.claude_path() is None


def test_the_newest_nvm_node_is_taken_by_its_number_not_its_letters(bare_mac):
    home, _ = bare_mac
    for version in ("v9.1.0", "v24.16.0", "v18.20.4", "v24.2.10"):
        _executable(home / ".nvm" / "versions" / "node" / version / "bin" / "claude")
    (home / ".nvm" / "versions" / "node" / "v99.0.0" / "bin").mkdir(parents=True)  # (no claude in it)
    assert local_settings.claude_path() == str(home / ".nvm" / "versions" / "node" / "v24.16.0" / "bin" / "claude")


def test_claude_is_found_through_the_login_shell(bare_mac, tmp_path, monkeypatch):
    _, calls = bare_mac
    claude = _executable(tmp_path / "elsewhere" / "claude")

    def shell(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout=f"welcome from .zprofile\n{claude}\n", stderr="")
    monkeypatch.setattr(local_settings.subprocess, "run", shell)
    assert local_settings.claude_path() == claude
    argv, kwargs = calls[0]
    assert argv == ["/bin/zsh", "-lc", "command -v claude"]
    assert kwargs["timeout"] == 3 and kwargs["stdin"] == subprocess.DEVNULL and not kwargs.get("shell")


@pytest.mark.parametrize("answer", ["", "claude", "alias claude=/x/claude", "/nonexistent/claude", "relative/claude"])
def test_a_login_shell_answer_that_is_not_an_absolute_executable_file_is_not_used(bare_mac, monkeypatch, answer):
    monkeypatch.setattr(local_settings.subprocess, "run",
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, stdout=answer + "\n", stderr=""))
    assert local_settings.claude_path() is None


def test_a_file_that_is_not_executable_from_the_login_shell_is_not_used(bare_mac, tmp_path, monkeypatch):
    plain = tmp_path / "plain" / "claude"
    plain.parent.mkdir()
    plain.write_text("x")
    plain.chmod(0o644)
    monkeypatch.setattr(local_settings.subprocess, "run",
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, stdout=f"{plain}\n", stderr=""))
    assert local_settings.claude_path() is None


def test_no_claude_is_none(bare_mac, monkeypatch):
    assert local_settings.claude_path() is None
    assert local_settings.ai_settings()["claudeFound"] is False

    def too_slow(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
    monkeypatch.setattr(local_settings.subprocess, "run", too_slow)
    local_settings._reset_claude_cache()  # (not found is kept for a minute: asked again)
    assert local_settings.claude_path() is None

    def broken(argv, **kwargs):
        raise FileNotFoundError(argv[0])  # (no /bin/zsh)
    monkeypatch.setattr(local_settings.subprocess, "run", broken)
    local_settings._reset_claude_cache()
    assert local_settings.claude_path() is None


def test_not_finding_claude_is_remembered_for_a_minute(bare_mac, monkeypatch):
    """The settings screen asks at each opening and every finished job asks too: on a Mac without claude the login
    shell is not started each time. The PATH and the places are looked at each time: a claude installed just now is
    found at once."""
    home, calls = bare_mac
    clock = [1000.0]
    monkeypatch.setattr(local_settings, "_now", lambda: clock[0])
    assert local_settings.claude_path() is None and len(calls) == 1
    clock[0] += 59.0
    assert local_settings.claude_path() is None and local_settings.ai_settings()["claudeFound"] is False
    assert len(calls) == 1  # (no second login shell inside the minute)
    installed = _executable(home / ".local" / "bin" / "claude")
    assert local_settings.claude_path() == installed and len(calls) == 1  # (found at once)
    Path(installed).unlink()
    local_settings._reset_claude_cache()  # (forgets the found place and the minute alike)
    assert local_settings.claude_path() is None and len(calls) == 2
    clock[0] += 59.0
    assert local_settings.claude_path() is None and len(calls) == 2
    clock[0] += 2.0  # (the minute is over)
    assert local_settings.claude_path() is None and len(calls) == 3


def test_the_first_place_found_is_kept_for_the_process(bare_mac):
    home, calls = bare_mac
    first = _executable(home / ".claude" / "local" / "claude")
    assert local_settings.claude_path() == first
    _executable(home / ".local" / "bin" / "claude")  # (earlier in the order, but found later: not taken)
    assert local_settings.claude_path() == first
    Path(first).unlink()  # (gone: looked for again)
    assert local_settings.claude_path() == str(home / ".local" / "bin" / "claude")
    assert calls == []


def test_the_app_takes_only_the_names_it_is_given_from_the_file_and_the_environment_wins(tmp_path, monkeypatch):
    """The app has no ./studio.sh to export .env.local: the server sets the names it is given from the file, a variable
    already in the environment wins (as ./studio.sh), and any other line of the file is left out of the environment."""
    env = tmp_path / ".env.local"
    env.write_text("MOTION_AI=claude-code\nANTHROPIC_API_KEY=sk-ant-from-file-0123456789\nMOTION_AI_EFFORT=low\n"
                   "PATH=/evil\nACTING_MODEL=a.gguf\nMOTION_AI_MODEL=\n")
    for name in ("MOTION_AI", "ANTHROPIC_API_KEY", "MOTION_AI_MODEL", "ACTING_MODEL"):
        monkeypatch.setenv(name, "")  # (set first, so that what the load sets is taken away after the test)
        monkeypatch.delenv(name)
    monkeypatch.setenv("MOTION_AI_EFFORT", "max")  # (set already: wins)
    path = os.environ["PATH"]
    taken = local_settings.load_env_names(env, ("MOTION_AI", "ANTHROPIC_API_KEY", "MOTION_AI_EFFORT", "MOTION_AI_MODEL"))
    environ = os.environ
    assert environ["MOTION_AI"] == "claude-code" and environ["ANTHROPIC_API_KEY"] == "sk-ant-from-file-0123456789"
    assert environ["MOTION_AI_EFFORT"] == "max" and "MOTION_AI_MODEL" not in environ  # (an empty value is no value)
    assert environ["PATH"] == path and "ACTING_MODEL" not in environ
    assert taken == ["MOTION_AI", "ANTHROPIC_API_KEY"]  # (the names, never the values: the caller may say them)
    assert local_settings.load_env_names(tmp_path / "none.env", ("MOTION_AI",)) == []  # (no file: nothing)
