"""This Mac's own settings (.env.local) and the AI connection of 모션 만들기 read from them.

.env.local (not committed, template .env.sample) holds KEY=value lines; ./studio.sh exports them to the studio server
(the environment's own win), so the server reads its settings from os.environ (ai_settings). The settings screen
writes one line of the file (write_env_value) and leaves every other line, comment and the order as they are.

The AI connection (docs/superpowers/specs/2026-11-09-motion-creator-design.md):
  MOTION_AI            api (the team's key, ANTHROPIC_API_KEY) | claude-code (`claude -p` on this Mac, the user's own
                       Claude Code login; for trying things) | fake (the examples, no network: the tests)
  MOTION_AI_MODEL      the model (MODEL)
  MOTION_AI_EFFORT     output_config.effort (EFFORT)
  MOTION_AI_DAILY_USD  the most the API may spend in a day (DAILY_USD), in dollars at PRICES
  MOTION_AI_MAX_TOKENS the most tokens of one answer through the API, thinking included (MAX_TOKENS, MAX_TOKENS_RANGE)
The key is never shown again: only that one is set and its last four characters. An unknown MOTION_AI is api.
"""
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env.local"

MODES = ("api", "claude-code", "fake")
MODEL = "claude-opus-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT = "high"
DAILY_USD = 10.0  # the day's limit of the team's key unless MOTION_AI_DAILY_USD says otherwise
MAX_TOKENS = 16000  # one answer's most through the API (thinking included) unless MOTION_AI_MAX_TOKENS says otherwise
# what MOTION_AI_MAX_TOKENS may be: the answer is not streamed, and the SDK refuses a non-streamed request whose
# answer may take over 10 minutes (it reckons an hour for 128,000 tokens: over ~21,333)
MAX_TOKENS_RANGE = (1000, 21000)
# dollars per 1M tokens (input, output). A model not here is priced as MODEL (the cost is shown as about so much)
PRICES = {"claude-opus-5-5": (4.00, 20.00)}

KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TAIL_FROM = 8  # a key's last four characters are shown only when it is longer than this
CLAUDE_HOME_BIN = Path.home() / ".local" / "bin" / "claude"  # (where Claude Code installs itself)


def _text(path):
    """The file's text as it is: no newline translated (read_text would make a lone CR a line break)."""
    return Path(path).read_bytes().decode("utf-8")


def _lines(text):
    """The file's lines split at "\\n" only, as ./studio.sh's `read` splits them (str.splitlines also splits at
    U+2028, \\x85, \\x0b...: a value holding one would read as two lines)."""
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines  # (a newline at the end ends the last line)


def _one_line(value):
    """No control character (\\n, \\r, \\0, \\x85, \\x0b, ...) and no Unicode line or paragraph separator in it."""
    return not any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") for c in value)


def read_env(path):
    """{key: value} of a .env file as ./studio.sh reads it: KEY=value lines with a plain name; spaces, a CR and quotes
    around the value dropped, a leading ~ made $HOME, an empty value left out. No file: {}."""
    try:
        text = _text(path)
    except FileNotFoundError:
        return {}
    out = {}
    for line in _lines(text):
        key, eq, value = line.partition("=")
        if not eq or not KEY_NAME.fullmatch(key):
            continue
        value = value.rstrip("\r").strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not value:
            continue
        if value.startswith("~"):
            value = os.environ.get("HOME", str(Path.home())) + value[1:]
        out.setdefault(key, value)  # (the first one, as ./studio.sh: a key set already is not set again)
    return out


def write_env_value(path, key, value):
    """Set key=value in the .env file at path: the key's line(s) changed in place, or one added at the end; every other
    line, comment and the order kept. A new file is made readable by this user only. ValueError for a name that is
    not a plain variable name or a value with a control character or a line separator in it (one would start
    another line)."""
    if not isinstance(key, str) or not KEY_NAME.fullmatch(key):
        raise ValueError(f"설정 이름이 올바르지 않습니다: {key!r}")
    if not isinstance(value, str) or not _one_line(value):
        raise ValueError(f"{key}: 값은 한 줄이어야 하고 제어 문자를 넣을 수 없습니다")
    path = Path(path)
    try:
        text = _text(path)
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        text, mode = "", 0o600
    lines = _lines(text)
    found = False
    for i, line in enumerate(lines):
        if "=" in line and line.partition("=")[0] == key:
            lines[i] = f"{key}={value}" + ("\r" if line.endswith("\r") else "")
            found = True
    if not found:
        lines.append(f"{key}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".env.", dir=path.parent)  # (written whole, then put in place)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write("".join(line + "\n" for line in lines))
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def claude_path():
    """Where Claude Code's `claude` is on this Mac (the PATH, then where it installs itself), or None."""
    found = shutil.which("claude")
    if found:
        return found
    return str(CLAUDE_HOME_BIN) if CLAUDE_HOME_BIN.is_file() and os.access(CLAUDE_HOME_BIN, os.X_OK) else None


def mode():
    m = os.environ.get("MOTION_AI", "").strip()
    return m if m in MODES else "api"


def model():
    return os.environ.get("MOTION_AI_MODEL", "").strip() or MODEL


def effort():
    e = os.environ.get("MOTION_AI_EFFORT", "").strip()
    return e if e in EFFORTS else EFFORT


def daily_usd():
    try:
        v = float(os.environ.get("MOTION_AI_DAILY_USD", ""))
    except ValueError:
        return DAILY_USD
    return v if v > 0 and v == v and v != float("inf") else DAILY_USD


def max_tokens():
    v = os.environ.get("MOTION_AI_MAX_TOKENS", "").strip()
    if not v.isdigit():
        return MAX_TOKENS
    return int(v) if MAX_TOKENS_RANGE[0] <= int(v) <= MAX_TOKENS_RANGE[1] else MAX_TOKENS


def price(model_name):
    """(input, output) dollars per token of a model (PRICES; a model not there as MODEL)."""
    per_million = PRICES.get(model_name, PRICES[MODEL])
    return per_million[0] / 1e6, per_million[1] / 1e6


def ai_settings():
    """The AI connection as the settings screen shows it. The key itself is never in it: only that one is set and its
    last four characters, and those only of a key longer than TAIL_FROM (of a short one they would give most of it
    away)."""
    import motion_ai  # (it reads these settings: imported here, not at the top)
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return {"mode": mode(), "keySet": bool(key), "keyTail": key[-4:] if len(key) > TAIL_FROM else None,
            "claudeFound": claude_path() is not None, "model": model(), "effort": effort(),
            "dailyUsd": daily_usd(), "maxTokens": max_tokens(), "spentTodayUsd": round(motion_ai.spent_today(), 4),
            "spentTotalUsd": round(motion_ai.spent_total(), 4)}
