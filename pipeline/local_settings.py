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
The key is never shown again: only that one is set and its last four characters.
"""
import os
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env.local"

MODES = ("api", "claude-code", "fake")
MODEL = "claude-opus-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT = "high"
DAILY_USD = 10.0  # the day's limit of the team's key unless MOTION_AI_DAILY_USD says otherwise
# dollars per 1M tokens (input, output). A model not here is priced as MODEL (the cost is shown as about so much)
PRICES = {"claude-opus-5-5": (4.00, 20.00)}

KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
CLAUDE_HOME_BIN = Path.home() / ".local" / "bin" / "claude"  # (where Claude Code installs itself)


def read_env(path):
    """{key: value} of a .env file as ./studio.sh reads it: KEY=value lines with a plain name; spaces, a CR and quotes
    around the value dropped, a leading ~ made $HOME, an empty value left out. No file: {}."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    out = {}
    for line in text.splitlines():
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
    not a plain variable name or a value on more than one line."""
    if not isinstance(key, str) or not KEY_NAME.fullmatch(key):
        raise ValueError(f"설정 이름이 올바르지 않습니다: {key!r}")
    if not isinstance(value, str) or "\n" in value or "\r" in value or "\0" in value:
        raise ValueError(f"{key}: 값은 한 줄이어야 합니다")
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        text, mode = "", 0o600
    lines = text.splitlines(keepends=True)
    found = False
    for i, line in enumerate(lines):
        if "=" in line and line.partition("=")[0] == key:
            end = line[len(line.rstrip("\r\n")):] or "\n"
            lines[i] = f"{key}={value}{end}"
            found = True
    if not found:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append(f"{key}={value}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".env.", dir=path.parent)  # (written whole, then put in place)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("".join(lines))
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


def price(model_name):
    """(input, output) dollars per token of a model (PRICES; a model not there as MODEL)."""
    per_million = PRICES.get(model_name, PRICES[MODEL])
    return per_million[0] / 1e6, per_million[1] / 1e6


def ai_settings():
    """The AI connection as the settings screen shows it. The key itself is never in it: only that one is set and its
    last four characters."""
    import motion_ai  # (it reads these settings: imported here, not at the top)
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return {"mode": mode(), "keySet": bool(key), "keyTail": key[-4:] if key else None,
            "claudeFound": claude_path() is not None, "model": model(), "effort": effort(),
            "dailyUsd": daily_usd(), "spentTodayUsd": round(motion_ai.spent_today(), 4)}
