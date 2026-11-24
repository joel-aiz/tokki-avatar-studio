"""This Mac's own settings (.env.local) and the AI connection of 모션 만들기 read from them.

.env.local (not committed, template .env.sample) holds KEY=value lines; ./studio.sh exports them to the studio server
(the environment's own win), so the server reads its settings from os.environ (ai_settings). The settings screen
writes one line of the file (write_env_value) and leaves every other line, comment and the order as they are.

The AI connection (docs/superpowers/specs/2026-11-09-motion-creator-design.md):
  MOTION_AI            api (the team's key, ANTHROPIC_API_KEY) | claude-code (`claude -p` on this Mac, the user's own
                       Claude Code login; for trying things) | fake (the examples, no network: the tests)
  MOTION_AI_MODEL      the model (MODEL)
  MOTION_AI_EFFORT     output_config.effort (EFFORT)
  MOTION_AI_MAX_TOKENS the most tokens of one answer through the API, thinking included (MAX_TOKENS, MAX_TOKENS_RANGE)
The API has no daily limit (the settings show what was spent today and in all, in dollars at PRICES). The key is never
shown again: only that one is set and its last four characters. An unknown MOTION_AI is api.
"""
import glob
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

import app_paths

ENV_FILE = app_paths.data_path(".env.local")  # where the settings screen writes (AVATAR_DATA_DIR, else the repository)

MODES = ("api", "claude-code", "fake")
MODEL = "claude-opus-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT = "high"
MAX_TOKENS = 32000  # one answer's most through the API (thinking included) unless MOTION_AI_MAX_TOKENS says otherwise
# what MOTION_AI_MAX_TOKENS may be: the top is the model's own most (the answer streams, so the SDK's refusal of a
# non-streamed answer that may take over 10 minutes does not apply)
MAX_TOKENS_RANGE = (1000, 128000)
# dollars per 1M tokens (input, output). A model not here is priced as MODEL (the cost is shown as about so much)
PRICES = {"claude-opus-5-5": (4.00, 20.00)}

KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TAIL_FROM = 8  # a key's last four characters are shown only when it is longer than this
# where Claude Code is installed, looked for in this order when the PATH has no `claude` (an app opened from Finder does
# not get the terminal's PATH). "~" is this user's home at the time of the look; the nvm line takes its newest node.
CLAUDE_PLACES = ("~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude",
                 "~/.nvm/versions/node/*/bin/claude", "~/.npm-global/bin/claude", "~/.volta/bin/claude")
# the last resort: what a login shell finds. `zsh -lc` reads ~/.zprofile and ~/.zlogin but not ~/.zshrc, so a PATH set
# only there is not seen (it is not the user's terminal)
CLAUDE_LOGIN_SHELL = ["/bin/zsh", "-lc", "command -v claude"]
CLAUDE_LOGIN_SHELL_TIMEOUT = 3  # seconds
CLAUDE_MISSING_SECONDS = 60  # a login shell that found no claude is not asked again for this long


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


def load_env_names(path, names):
    """The app's ./studio.sh: each of `names` that the .env file at path gives (read_env) set in os.environ, unless the
    environment has it already (it wins, as with ./studio.sh). Any other line of the file stays out of the environment.
    -> the names set, never their values (the caller may say them)."""
    taken = []
    for key, value in read_env(path).items():
        if key in names and key not in os.environ:
            os.environ[key] = value
            taken.append(key)
    return taken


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


_claude_found = None  # (the first place found, kept for the process)
_shell_missing_until = 0.0  # (the login shell found no claude: not asked again before this time, by _now())


def _now():
    return time.monotonic()


def _reset_claude_cache():
    """Forget the place claude_path kept and the minute a login shell was not asked again (for the tests)."""
    global _claude_found, _shell_missing_until
    _claude_found = None
    _shell_missing_until = 0.0


def _runnable(path):
    return os.path.isfile(path) and os.access(path, os.X_OK)


def _node_version(path):
    """(24, 16, 0) for .../versions/node/v24.16.0/bin/claude, so that v24.16.0 is newer than v9.1.0; None when the
    folder is not named as a version."""
    folder = os.path.basename(os.path.dirname(os.path.dirname(path)))
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", folder)
    return tuple(int(n) for n in m.group(1).split(".")) if m else None


def _claude_in_places():
    """The first of CLAUDE_PLACES that has a runnable claude (a place with a `*` gives its newest node version)."""
    home = glob.escape(os.path.expanduser("~"))
    for place in CLAUDE_PLACES:
        found = [m for m in glob.glob(home + place[1:] if place.startswith("~") else place) if _runnable(m)]
        if "*" in place:
            found = sorted((m for m in found if _node_version(m)), key=_node_version, reverse=True)
        if found:
            return found[0]
    return None


def _claude_from_login_shell():
    """What the user's login shell says `claude` is: the answer's last line when it is the absolute path of an
    executable file. Prints nothing, and gives up after CLAUDE_LOGIN_SHELL_TIMEOUT seconds or on any error."""
    try:
        done = subprocess.run(CLAUDE_LOGIN_SHELL, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, errors="replace",
                              timeout=CLAUDE_LOGIN_SHELL_TIMEOUT, shell=False)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    answer = lines[-1] if lines else ""  # (a profile may print something before `command -v` does)
    return answer if os.path.isabs(answer) and _runnable(answer) else None


def claude_path():
    """Where Claude Code's `claude` is on this Mac, or None: the PATH, then where it installs itself (CLAUDE_PLACES),
    then the login shell (only when those found nothing). The first one found is kept for the process. A login shell
    that found nothing is not started again for CLAUDE_MISSING_SECONDS (the settings screen and each finished job ask),
    while the PATH and the places are looked at each time: a claude installed meanwhile is found at once."""
    global _claude_found, _shell_missing_until
    if _claude_found and _runnable(_claude_found):
        return _claude_found
    found = shutil.which("claude") or _claude_in_places()
    if not found and _now() >= _shell_missing_until:
        found = _claude_from_login_shell()
        if not found:
            _shell_missing_until = _now() + CLAUDE_MISSING_SECONDS
    _claude_found = found
    return found


def mode():
    m = os.environ.get("MOTION_AI", "").strip()
    return m if m in MODES else "api"


def model():
    return os.environ.get("MOTION_AI_MODEL", "").strip() or MODEL


def effort():
    e = os.environ.get("MOTION_AI_EFFORT", "").strip()
    return e if e in EFFORTS else EFFORT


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
            "maxTokens": max_tokens(), "spentTodayUsd": round(motion_ai.spent_today(), 4),
            "spentTotalUsd": round(motion_ai.spent_total(), 4)}
