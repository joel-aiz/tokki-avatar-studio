import base64
import copy
import io
import json
import socket
import struct
import subprocess
import sys
import threading
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest
from PIL import Image

try:
    import httpx2 as httpx  # (the HTTP library under the SDK: its errors come through as they are once the answer streams)
except ImportError:
    import httpx

import catalog_rig
import local_settings
import motion_ai
import motion_brief
import motion_edit
import motion_graphics
import motion_parts
import motion_plan
import motion_style
from motion_graphics_samples import flame, from_rest
from rig_model import BoneMotion, Motion, Track
from test_motion_plan import PLAN, angry

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = json.loads((ROOT / "catalog" / "motion_create_examples.json").read_text())["examples"]


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (220, 20, 20)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


PNG_B64 = _png()


def example(example_id):
    """An example's edit layer (catalog/motion_create_examples.json), as the AI would answer it."""
    return copy.deepcopy(next(e["edit"] for e in EXAMPLES if e["id"] == example_id))


def example_brief(example_id):
    """An example's brief, as the AI would answer it."""
    return copy.deepcopy(next(e["brief"] for e in EXAMPLES if e["id"] == example_id))


GOOD_BRIEF = BRIEF = example_brief("flame")   # (an effect over the head top)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """A usage record of the test's own and the settings' defaults, whatever this Mac's environment says."""
    monkeypatch.setenv("AVATAR_MOTION_AI_USAGE", str(tmp_path / "usage.jsonl"))
    for k in ("MOTION_AI", "MOTION_AI_MODEL", "MOTION_AI_EFFORT", "MOTION_AI_MAX_TOKENS"):
        monkeypatch.delenv(k, raising=False)


def _api_error(kind, status):
    """A real SDK error over a stand-in of the HTTP request and response (what its constructor reads of them)."""
    request = SimpleNamespace(method="POST", url="https://api.anthropic.com/v1/messages")
    if kind is anthropic.APIConnectionError:
        return kind(request=request)
    if kind is anthropic.APITimeoutError:
        return kind(request)
    response = SimpleNamespace(status_code=status, request=request, headers={})
    return kind("Error code: %d - invalid x-api-key" % status, response=response,
                body={"type": "error", "error": {"type": "some_error", "message": "invalid x-api-key"}})


class Calls(list):
    """What the fake client was asked: the keyword arguments of each stream() call."""

    @property
    def streamed(self):
        return len(self)

    @property
    def kwargs(self):
        return self[-1]


class FakeStream:
    """What beta.messages.stream() returns: the request is made on entering (as the SDK's does), so an error is raised
    there; get_final_message() reads the answer as it comes in, so an error of the connection breaking off is raised
    there (broke); else it is the whole message."""

    def __init__(self, entered, message, broke=None):
        self.entered, self.message, self.broke = entered, message, broke

    def __enter__(self):
        self.entered()
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        if self.broke is not None:
            raise self.broke
        return self.message


def fake_anthropic(monkeypatch, edit=None, raise_auth=False, error=None, stop_reason="end_turn",
                   tokens=(5200, 3100), broke=None):
    """The API mode with a client of the test's own (motion_ai._client): it keeps what it was asked and answers the
    edit as the SDK's streamed message does (a text block of JSON, the stop reason, the usage), or raises: error on
    entering the stream, broke while the answer comes in. Only beta.messages.stream exists on it: a call to create
    would fail."""
    monkeypatch.setenv("MOTION_AI", "api")
    if not motion_ai.os.environ.get("ANTHROPIC_API_KEY"):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-0000")
    calls = Calls()
    if raise_auth:
        error = _api_error(anthropic.AuthenticationError, 401)

    def entered():
        if error is not None:
            raise error

    def stream(**kw):
        calls.append(kw)
        message = SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=json.dumps(edit))],
            stop_reason=stop_reason, usage=SimpleNamespace(input_tokens=tokens[0], output_tokens=tokens[1]))
        return FakeStream(entered, message, broke)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    monkeypatch.setattr(motion_ai, "_client", lambda: client)
    return calls


@pytest.fixture
def fake_client(monkeypatch):
    return fake_anthropic(monkeypatch, edit=example("hungry"))


def fake_claude(monkeypatch, edit=None, result=None, returncode=0, stderr=""):
    """The Claude Code mode with a claude of the test's own (subprocess.run): it keeps each argv (and the call's
    options in .runs) and prints what claude -p prints, a single result or, with --input-format stream-json, events
    a line each."""
    monkeypatch.setenv("MOTION_AI", "claude-code")
    monkeypatch.setattr(local_settings, "claude_path", lambda: "/opt/fake/claude")
    argv = []
    fake_claude.runs = []

    def run(args, **kw):
        argv.append(list(args))
        fake_claude.runs.append(kw)
        out = result if result is not None else {
            "type": "result", "subtype": "success", "is_error": False, "result": json.dumps(edit),
            "structured_output": edit, "stop_reason": "tool_use", "total_cost_usd": 0.0789,
            "usage": {"input_tokens": 2, "output_tokens": 900},
            "modelUsage": {"claude-opus-5-5": {"inputTokens": 2, "outputTokens": 900, "cacheReadInputTokens": 0,
                                               "cacheCreationInputTokens": 7000, "costUSD": 0.0789}}}
        if "--input-format" in args:
            text = "\n".join(json.dumps(x) for x in ({"type": "system", "subtype": "init"},
                                                     {"type": "assistant", "message": {}}, out))
        else:
            text = json.dumps(out)
        return subprocess.CompletedProcess(args, returncode, stdout=text if returncode == 0 else "", stderr=stderr)
    monkeypatch.setattr(motion_ai.subprocess, "run", run)
    return argv


def usage_log(tmp_path, today_usd, monkeypatch):
    """A usage record that has spent today_usd today through the API (and more yesterday and through Claude Code)."""
    path = tmp_path / "usage.jsonl"
    rows = [{"date": (date.today() - timedelta(days=1)).isoformat(), "mode": "api", "costUsd": 50.0},
            {"date": date.today().isoformat(), "mode": "api", "costUsd": today_usd},
            {"date": date.today().isoformat(), "mode": "claude-code", "costUsd": 9.0}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    monkeypatch.setenv("AVATAR_MOTION_AI_USAGE", str(path))
    return path


# ---- the API

def test_the_api_request(monkeypatch):  # 가짜 client: 받은 인자를 기록하고 예시 edit를 담은 응답을 돌려준다
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    out = motion_ai.generate("배고파하는 모션", None, [{"mediaType": "image/png", "data": PNG_B64}])
    kw = calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["effort"] == "high" and kw["fallbacks"] == "default"
    assert any(b["type"] == "image" for b in kw["messages"][0]["content"])
    u = out["usage"]
    assert u["costUsd"] == pytest.approx(u["inputTokens"] * 4e-6 + u["outputTokens"] * 20e-6)


def test_the_api_request_in_full(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    monkeypatch.setenv("MOTION_AI_EFFORT", "medium")
    out = motion_ai.generate("배고파하는 모션", None, [{"mediaType": "image/png", "data": PNG_B64}])
    kw = calls[0]
    assert kw["output_config"] == {"format": {"type": "json_schema", "schema": motion_edit.EDIT_SCHEMA},
                                   "effort": "medium"}
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["max_tokens"] == 32000
    assert "thinking" not in kw and "tool_choice" not in kw and "temperature" not in kw
    blocks = kw["messages"][0]["content"]
    assert [m["role"] for m in kw["messages"]] == ["user"]  # (no prefill)
    assert blocks[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG_B64}}
    assert blocks[-1]["type"] == "text" and "배고파하는 모션" in blocks[-1]["text"]
    assert isinstance(kw["system"], str) and "lid_heavy" in kw["system"]
    assert out == {"edit": example("hungry"), "mode": "api",
                   "usage": {"inputTokens": 5200, "outputTokens": 3100, "costUsd": pytest.approx(0.0828)}}
    assert motion_ai.spent_today() == pytest.approx(0.0828)
    row = json.loads(Path(motion_ai.usage_path()).read_text().splitlines()[-1])
    assert row["mode"] == "api" and row["model"] == "claude-opus-5-5" and row["inputTokens"] == 5200
    assert row["date"] == date.today().isoformat() and "배고파" not in json.dumps(row, ensure_ascii=False)


def test_the_api_asks_for_the_most_tokens_set(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "20000")
    motion_ai.generate("배고파하는 모션", None, None)
    assert calls[0]["max_tokens"] == 20000


def test_an_auth_error_never_carries_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    fake_anthropic(monkeypatch, raise_auth=True)
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.generate("x", None, None)
    assert "sk-ant" not in str(e.value) and "abcd" not in str(e.value)


@pytest.mark.parametrize("kind, status, said", [
    (anthropic.AuthenticationError, 401, "API 키가 맞지 않습니다"),
    (anthropic.PermissionDeniedError, 403, "403"),
    (anthropic.NotFoundError, 404, "claude-opus-5-5"),
    (anthropic.RateLimitError, 429, "요청이 많아 잠시 뒤에 다시"),
    (anthropic.BadRequestError, 400, "400"),
    (anthropic.InternalServerError, 500, "500"),
    (anthropic.APITimeoutError, None, "늦어"),
    (anthropic.APIConnectionError, None, "연결"),
])
def test_the_api_errors_are_said_in_korean_with_their_status_only(monkeypatch, kind, status, said):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    fake_anthropic(monkeypatch, error=_api_error(kind, status))
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.generate("x", None, None)
    text = str(e.value)
    assert said in text and "abcd" not in text and "invalid x-api-key" not in text
    assert e.value.__cause__ is None and e.value.__suppress_context__  # (the SDK's error is not carried along)


@pytest.mark.parametrize("broke, said", [
    (httpx.ReadError("Connection reset by peer, key sk-ant-secret-abcd"), "연결이 끊겼습니다"),
    (httpx.RemoteProtocolError("peer closed connection without sending complete message body"), "연결이 끊겼습니다"),
    (httpx.ReadTimeout("timed out"), "늦어"),
    (RuntimeError('Unexpected event order, got content_block_delta before "message_start" sk-ant-secret-abcd'),
     "(RuntimeError)"),
    (AssertionError(), "(AssertionError)"),
])
def test_an_answer_that_breaks_off_while_it_streams_is_said_in_korean(monkeypatch, broke, said):
    """The SDK lets the HTTP library's errors (and a malformed event's) through as they are once the answer has
    begun to come in: the page shows only a MotionAIError's message, so each is said here, with no word of the
    error itself."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    fake_anthropic(monkeypatch, edit=example("hungry"), broke=broke)
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.generate("x", None, None)
    text = str(e.value)
    assert said in text and "abcd" not in text and "sk-ant" not in text and "Connection reset" not in text
    assert e.value.__cause__ is None and e.value.__suppress_context__


@pytest.mark.parametrize("how", ["reset", "closed"])
def test_a_real_connection_lost_mid_stream_is_said_in_korean(monkeypatch, how):
    """The real SDK against a local server that starts the answer (message_start) and then drops the connection: a
    reset, or a close before the chunked body is complete. No network, no key."""
    start = {"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "content": [], "model": "claude-opus-5-5",
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}}
    event = f"event: message_start\ndata: {json.dumps(start)}\n\n".encode()
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        conn, _ = server.accept()
        with conn:
            conn.settimeout(5)
            got = b""
            while b"\r\n\r\n" not in got:  # (the request's head; its body is left unread)
                got += conn.recv(65536)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n"
                         + b"%x\r\n" % len(event) + event + b"\r\n")
            if how == "reset":
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # (close sends RST)
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    monkeypatch.setenv("MOTION_AI", "api")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    monkeypatch.setattr(motion_ai, "_client", lambda: anthropic.Anthropic(
        base_url=f"http://127.0.0.1:{server.getsockname()[1]}", max_retries=0, timeout=5))
    try:
        with pytest.raises(motion_ai.MotionAIError) as e:
            motion_ai.generate("x", None, None)
    finally:
        thread.join(10)
        server.close()
    assert "연결이 끊겼습니다" in str(e.value) and "abcd" not in str(e.value) and e.value.__cause__ is None


def test_no_key_stops_before_calling(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(motion_ai.MotionAIError, match="API 키"):
        motion_ai.generate("x", None, None)
    assert calls == []


@pytest.mark.parametrize("stop, said", [("refusal", "거절"), ("max_tokens", "잘렸")])
def test_a_refused_or_cut_answer_is_an_error_and_its_usage_is_kept(monkeypatch, stop, said):
    fake_anthropic(monkeypatch, edit=example("hungry"), stop_reason=stop)
    with pytest.raises(motion_ai.MotionAIError, match=said):
        motion_ai.generate("x", None, None)
    assert motion_ai.spent_today() > 0


def test_an_answer_that_is_not_json_is_an_error(monkeypatch):
    fake_anthropic(monkeypatch, edit=None)
    with pytest.raises(motion_ai.MotionAIError, match="읽지 못했습니다"):
        motion_ai.generate("x", None, None)


def test_the_api_is_asked_whatever_was_spent_today(fake_client, tmp_path, monkeypatch):
    usage_log(tmp_path, today_usd=1e6, monkeypatch=monkeypatch)
    assert motion_ai.spent_today() >= 1e6
    got = motion_ai.generate("웃기", None, None)
    assert fake_client.streamed == 1 and got["mode"] == "api"


def test_the_answer_is_streamed_with_32000_tokens_by_default(fake_client):
    motion_ai.generate("웃기", None, None)
    assert fake_client.kwargs["max_tokens"] == 32000
    assert fake_client.kwargs["output_config"]["format"]["schema"] == motion_edit.EDIT_SCHEMA


def test_spent_today_counts_the_api_only(monkeypatch, tmp_path):
    usage_log(tmp_path, today_usd=1.2, monkeypatch=monkeypatch)
    assert motion_ai.spent_today() == pytest.approx(1.2)
    assert local_settings.ai_settings()["spentTodayUsd"] == pytest.approx(1.2)


# ---- Claude Code

def test_the_claude_code_call(monkeypatch):  # subprocess.run 가짜: argv 기록
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None)
    assert argv[0][:2] == ["claude", "-p"] and "--json-schema" in argv[0] and "--output-format" in argv[0]
    assert argv[0][argv[0].index("--tools") + 1] == ""


def test_the_claude_code_call_in_full(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    out = motion_ai.generate("하품하는 모션", None, None)
    a, kw = argv[0], fake_claude.runs[0]
    assert a[a.index("--output-format") + 1] == "json" and json.loads(a[a.index("--json-schema") + 1]) == \
        motion_edit.EDIT_SCHEMA
    assert a[a.index("--model") + 1] == "claude-opus-5-5" and a[a.index("--effort") + 1] == "high"
    assert "lid_heavy" in a[a.index("--system-prompt") + 1] and "--no-session-persistence" in a
    assert not any("하품" in x for x in a)  # (the request goes in on stdin, not as an argument)
    assert "하품하는 모션" in kw["input"] and kw["executable"] == "/opt/fake/claude" and not kw.get("shell")
    assert "ANTHROPIC_API_KEY" not in kw["env"]  # (the user's own login, not the team's key)
    assert kw["cwd"] != str(ROOT) and kw["timeout"]
    assert out["edit"] == example("hungry") and out["mode"] == "claude-code"
    assert out["usage"] == {"inputTokens": 7002, "outputTokens": 900, "costUsd": pytest.approx(0.0789)}


def test_claude_code_loads_nothing_of_the_users_own(monkeypatch):
    """--tools "" turns off the built-in tools only: the user's MCP servers (their tools), hooks, CLAUDE.md, skills
    and settings files are kept out too, so the model can read and run nothing and gets the same instructions as
    the API (the flags as `claude --help` of Claude Code 2.1 names them)."""
    for images in (None, [{"mediaType": "image/png", "data": PNG_B64}]):
        argv = fake_claude(monkeypatch, edit=example("hungry"))
        motion_ai.generate("배고파하는 모션", None, images)
        a = argv[0]
        assert "--strict-mcp-config" in a and "--mcp-config" not in a  # (no MCP server at all)
        assert "--safe-mode" in a and "--disable-slash-commands" in a
        assert a[a.index("--setting-sources") + 1] == "" and a[a.index("--tools") + 1] == ""
        assert "--bare" not in a  # (it reads an API key only: the user's own login would not be used)


def test_claude_code_takes_the_images_through_stream_json(monkeypatch):
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    out = motion_ai.generate("배고파하는 모션", None, [{"mediaType": "image/png", "data": PNG_B64}] * 3)
    a = argv[0]
    assert a[a.index("--input-format") + 1] == "stream-json" and a[a.index("--output-format") + 1] == "stream-json"
    assert a[a.index("--tools") + 1] == "" and "--json-schema" in a
    sent = json.loads(fake_claude.runs[0]["input"])
    assert sent["type"] == "user" and sent["message"]["role"] == "user"
    content = sent["message"]["content"]
    assert [b["type"] for b in content] == ["image", "image", "image", "text"] and "배고파하는 모션" in content[-1]["text"]
    assert "3 images are references" in content[-1]["text"]
    assert out["edit"] == example("hungry")


def test_up_to_three_images_go_first_in_order_and_the_request_says_how_many():
    one, two = {"mediaType": "image/png", "data": PNG_B64}, {"mediaType": "image/gif", "data": PNG_B64}
    _, content = motion_ai.build_messages("불꽃", None, [one, two])
    assert [b.get("source", {}).get("media_type") for b in content[:2]] == ["image/png", "image/gif"]
    assert "The attached 2 images are references only" in content[-1]["text"]
    _, content = motion_ai.build_messages("불꽃", None, [one])
    assert "The attached image is a reference only" in content[-1]["text"]
    for none in (None, []):
        _, content = motion_ai.build_messages("불꽃", None, none)
        assert [b["type"] for b in content] == ["text"] and "attached" not in content[0]["text"]


@pytest.mark.parametrize("result, returncode, stderr, said", [
    ({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login"}, 0, "",
     "로그인"),
    (None, 1, "Invalid API key · Please run /login", "로그인"),
    (None, 1, "something broke", "종료 코드 1"),
    ({"type": "result", "subtype": "error_max_structured_output_retries", "is_error": True, "result": ""}, 0, "",
     "error_max_structured_output_retries"),
])
def test_claude_code_failures(monkeypatch, result, returncode, stderr, said):
    fake_claude(monkeypatch, result=result, returncode=returncode, stderr=stderr)
    with pytest.raises(motion_ai.MotionAIError, match=said):
        motion_ai.generate("x", None, None)


def test_claude_code_not_on_this_mac(monkeypatch):
    fake_claude(monkeypatch, edit=example("hungry"))
    monkeypatch.setattr(local_settings, "claude_path", lambda: None)
    with pytest.raises(motion_ai.MotionAIError, match="claude"):
        motion_ai.generate("x", None, None)


# ---- fake

def test_fake_answers_the_examples_for_nothing(monkeypatch):
    monkeypatch.setenv("MOTION_AI", "fake")
    cry = catalog_rig.all_motions()["cry"]
    out = motion_ai.generate("슬픈데 웃는 모습", cry, None)
    assert out["edit"] == example("sad_smile") and out["mode"] == "fake"
    assert out["usage"] == {"inputTokens": 0, "outputTokens": 0, "costUsd": 0.0}
    motion_edit.clean_edit(out["edit"], cry)
    assert motion_ai.generate("배고파", None, None)["edit"] == example("hungry")
    assert not Path(motion_ai.usage_path()).exists()


# ---- what is sent

def test_the_system_text_carries_the_rules_the_vocabulary_the_motions_and_the_examples():
    system, content = motion_ai.build_messages("배고파하는 모션", None, None)
    vocab = motion_edit.vocabulary()
    for ch in vocab["channels"]:
        assert ch["name"] in system
    for names in (vocab["marks"], vocab["effects"], vocab["gestures"], vocab["expressions"]):
        for name in names:
            assert name in system
    for m in ("idle", "cry", "tired", "look_around"):
        assert f"{m} " in system or f"{m}:" in system
    assert "슬픔 · 울음" in system and "[8, 110]" in system
    for e in EXAMPLES:
        assert e["request"] in system
    for rule in ("rest", "face_span", "elbow", "jump"):
        assert rule in system.lower()
    assert [b["type"] for b in content] == ["text"] and "배고파하는 모션" in content[0]["text"]
    assert len(system.encode()) < 60_000


def test_a_base_is_described_within_20_kb():
    cry = catalog_rig.all_motions()["cry"]
    _, content = motion_ai.build_messages("입은 웃게", cry, None)
    text = content[-1]["text"]
    assert "cry" in text and "120" in text and "[8, 110]" in text and "mouth" in text
    big = Motion("big", 30, 90, face_span=(6, 80))
    for i in range(3000):
        big.bones[f"bone_{i:04d}_with_a_long_name"] = BoneMotion(rotate=Track([(0, 0), (45, i % 7 + 1), (90, 0)]))
    summary = motion_ai.base_summary(big)
    assert len(summary.encode()) <= motion_ai.BASE_LIMIT and "bone_0000_with_a_long_name" in summary
    assert "생략" in summary


def test_the_base_summary_names_its_graphics():  # 그림은 이름으로 drop: 조각의 뼈·투명도 줄은 따로 적지 않는다
    from motion_graphics_samples import flame, from_rest
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    base = motion_edit.build(edit, None, "u_b")
    summary = motion_ai.base_summary(base)
    assert '- graphic flame (top, 2 pieces): may go in "drop"' in summary.splitlines()
    assert "g_flame" not in summary
    # (first: a base past the limit still names its graphics)
    for i in range(3000):
        base.bones[f"bone_{i:04d}_with_a_long_name"] = BoneMotion(rotate=Track([(0, 0), (30, i % 7 + 1), (60, 0)]))
    summary = motion_ai.base_summary(base)
    assert "graphic flame" in summary and "생략" in summary and len(summary.encode()) <= motion_ai.BASE_LIMIT


GOOD_IMAGE = {"mediaType": "image/png", "data": PNG_B64}


@pytest.mark.parametrize("images, said", [
    ([{"mediaType": "image/tiff", "data": PNG_B64}], "형식"),
    ([{"mediaType": "image/png", "data": "!!not base64!!"}], "이미지"),
    ([{"mediaType": "image/png", "data": base64.b64encode(b"\0" * (5 * 1024 * 1024 + 1)).decode()}], "5 MB"),
    (["not a dict"], "이미지"),
    (GOOD_IMAGE, "이미지"),  # (one image, not a list of them)
    ([GOOD_IMAGE] * 4, "3장까지"),
    ([GOOD_IMAGE, {"mediaType": "image/tiff", "data": PNG_B64}], "형식"),  # (a bad one after a good one)
])
def test_bad_images_are_refused_before_calling(monkeypatch, images, said):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    with pytest.raises(motion_ai.MotionAIError, match=said):
        motion_ai.generate("x", None, images)
    assert calls == []


def test_the_studio_starts_without_the_anthropic_package():
    """A .venv made before 모션 만들기 has no anthropic: ./studio.sh and ./run.sh install it (their import check has it),
    and till then the server still starts; only the API way of asking says the package is missing (Korean)."""
    for script in ("studio.sh", "run.sh"):
        check = next(line for line in (ROOT / script).read_text().splitlines() if '-c "import numpy' in line)
        assert "anthropic" in check, script
    code = (
        "import sys; sys.modules['anthropic'] = None\n"  # (import anthropic raises ImportError)
        f"sys.path[:0] = [{str(ROOT / 'pipeline')!r}, {str(ROOT / 'tools')!r}]\n"
        "import os; os.environ.update(MOTION_AI='api', ANTHROPIC_API_KEY='sk-ant-test-0000')\n"
        "import studio_server, motion_ai\n"
        "try:\n"
        "    motion_ai.generate('x', None, None)\n"
        "except motion_ai.MotionAIError as e:\n"
        "    print('SAID', e)\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "SAID anthropic 패키지가 없습니다" in done.stdout


# ---- new graphics: how to draw them, the designer's way, the draft to go on from

FLAME_REQUEST = "화남을 진행하면서 머리 이마 위로 불꽃이 위로 로켓처럼 폭팔하는 모션"


def test_the_system_text_teaches_graphics_from_the_reference():
    t = motion_ai.system_text()
    assert "graphics" in t and motion_graphics.PALETTE["mark_red"] in t and "no new drawings" not in t
    assert all(name in t for name in motion_graphics.ANCHORS)
    print(f"\nsystem text: {len(t)} characters")


def test_the_system_text_says_the_limits_as_the_warnings_and_cleaning_hold_them():
    """The fast warning's number as the warning and the docs say it (1.02, not 1.0); the marks' anchors only of the
    marks the overlap warning knows; the graphics' cap counting the base's kept ones."""
    t = motion_ai.system_text()
    ref = motion_graphics.reference()
    fast = f"{motion_graphics.FAST * ref['speed']:.2f}"
    assert f"past {fast} r is warned" in t and fast == "1.02"
    assert "1.02r" in (ROOT / "docs" / "motion-creator.md").read_text()
    listed = motion_ai._mark_anchors(ref)
    assert f"the marks show at {listed})" in t
    assert "anger" in listed and "top (stars)" in listed, listed
    for unknown in ("sweat", "sigh", "heartbeat", "wink_star"):
        assert unknown not in listed, listed
    assert "the base's graphics it keeps counted" in t


def test_the_system_text_shows_the_marks_in_the_answers_form():
    """The marks' shapes go in as the answer is to be written (paint + color, a circle's rx == ry), with the rules
    cleaning enforces: the palette by name, the sizes and lines of the marks, the room around each anchor."""
    t = motion_ai.system_text()
    ref = motion_graphics.reference()
    shown = [n for n in ref["marks"] if f"- {n} (" in t]
    assert len(shown) >= 6 and "anger" in shown
    assert t.count("\n# New graphics\n") == 1
    section = t.split("\n# New graphics\n")[1].split("\n# The vocabulary")[0]
    assert "- The marks there are" in section and "- anger (spot)" in section  # (the examples are in it)
    assert '"paint": "stroke"' in section and '"fill":' not in section
    assert ref["marks"]["anger"]["shapes"][0]["d"] in section
    # outlines are never a second shape; a mark's anchor is not drawn at while it shows
    assert "never a line of another color around a fill" in section
    assert "not at a mark's anchor while that mark shows" in section and "top (stars)" in section
    for name in motion_graphics.ANCHORS:
        assert f"  - {name}: " in section
    for name, color in motion_graphics.PALETTE.items():
        assert f"{name} {color}" in t
    assert f"{ref['markMax']:g}" in t and f"{ref['strokes'][0]:g}" in t and f"{ref['strokes'][1]:g}" in t
    up_from_top = ref["anchors"]["top"][1] / ref["r"]
    assert f"up {up_from_top:.1f}" in t
    for cmd in ("M L H V C Q Z", str(motion_graphics.MAX_PIECES), str(motion_graphics.SHOW_FRAMES)):
        assert cmd in t


def test_the_system_text_is_the_same_both_ways_of_asking(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None, style="new")
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None, style="new")
    a = argv[0]
    assert calls[0]["system"] == a[a.index("--system-prompt") + 1] == motion_ai.system_text()


def test_the_style_and_the_draft_to_change_go_into_the_request():
    _, content = motion_ai.build_messages("더 천천히", None, None, style="new", previous={"keys": [], "graphics": []})
    text = content[-1]["text"]
    assert "Style: new" in text and "The draft to change" in text
    assert text.index("더 천천히") < text.index("The draft to change")


def test_the_style_is_reuse_by_default_and_said_in_english():
    _, content = motion_ai.build_messages("웃기", None, None)
    text = content[-1]["text"]
    assert "Style: reuse — " in text and "The draft to change" not in text
    assert set(motion_ai.STYLES) == {"reuse", "new"}


def test_the_draft_to_change_is_sent_as_given():
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    _, content = motion_ai.build_messages("더 천천히, 조금 작게", None, None, previous=edit)
    text = content[-1]["text"]
    sent = json.loads(text.split("The draft to change (keep all the request does not ask to change, its graphics' "
                                 "shapes too):\n", 1)[1].split("\n\n")[0])
    assert sent == edit


def test_an_unknown_style_is_refused():
    with pytest.raises(motion_ai.MotionAIError):
        motion_ai.build_messages("웃기", None, None, style="wild")


def test_a_draft_that_is_not_an_edit_layer_is_refused():
    with pytest.raises(motion_ai.MotionAIError):
        motion_ai.build_messages("웃기", None, None, previous=["not", "a", "dict"])


def test_the_flame_example_cleans_without_fixes():
    ex = next(e for e in motion_ai._examples() if e.get("edit", {}).get("graphics"))
    assert ex["base"] == "angry" and ex["request"] == FLAME_REQUEST
    base = catalog_rig.all_motions()[ex["base"]]
    edit, fixes = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
    assert fixes == []
    g = edit["graphics"][0]
    assert g["anchor"] in ("top", "forehead") and 4 <= len(g["pieces"]) <= motion_graphics.MAX_PIECES
    m = motion_edit.build(edit, base, "u_flame")
    assert [w for w in motion_style.style_warnings(m) if "새 그림" in w] == []
    assert ex["request"] in motion_ai.system_text()


def test_fake_answers_the_flame_example(monkeypatch):
    monkeypatch.setenv("MOTION_AI", "fake")
    angry = catalog_rig.all_motions()["angry"]
    out = motion_ai.generate(FLAME_REQUEST, angry, None, style="new")
    assert out["edit"] == example("flame") and out["edit"]["graphics"]


def test_an_empty_request_is_refused(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    with pytest.raises(motion_ai.MotionAIError, match="요청"):
        motion_ai.generate("   ", None, None)
    assert calls == []


# ---- the brief (지시서): asked first, short; the make follows it

def _base_of(ex):
    return catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None


def _brief_text_sent(calls):
    return calls[0]["messages"][0]["content"][-1]["text"]


def _cleaned(brief, base=None):
    """A brief as the AI answers it, cleaned (motion_brief.clean_brief)."""
    return motion_brief.clean_brief(copy.deepcopy(brief), base)[0]


def test_each_example_has_a_brief_of_the_ai_s_form_that_cleans_with_nothing_to_fix():
    for ex in EXAMPLES:
        base = _base_of(ex)
        assert set(ex["brief"]) == set(motion_brief.BRIEF_SCHEMA["properties"]), ex["id"]   # (the AI's form)
        assert isinstance(ex["brief"]["rows"], list) and isinstance(ex["brief"]["steps"], list), ex["id"]
        brief, fixes = motion_brief.clean_brief(copy.deepcopy(ex["brief"]), base)
        assert fixes == [], (ex["id"], fixes)
        assert brief["frames"] == ex["edit"]["frames"] and brief["action"] and motion_brief.makeable(brief), ex["id"]
        # (the example's edit is the make that follows it: nothing off the brief)
        edit, _ = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
        held, _ = motion_brief.apply_brief(edit, brief)
        made = motion_edit.build(held, base, "draft")
        assert motion_brief.brief_warnings(made, held, brief, base=base) == [], ex["id"]
    # (a graphic only in the flame example, as its edit has; the other three have rows of chips)
    assert [bool(e["brief"]["graphics"]) for e in EXAMPLES] == [e["id"] == "flame" for e in EXAMPLES]
    assert [bool(e["brief"]["rows"]) for e in EXAMPLES] == [e["id"] != "flame" for e in EXAMPLES]
    rows = {e["id"]: _cleaned(e["brief"], _base_of(e))["rows"] for e in EXAMPLES}
    assert "lower" in rows["hungry"]["head"] and "heavy" in rows["hungry"]["eyes"]
    assert rows["glad_nod"]["head"] == ["g_nod"] and _cleaned(EXAMPLES[1]["brief"])["feeling"] == "joy"
    assert "teary" in rows["sad_smile"]["eyes"] and "smile" in rows["sad_smile"]["mouth"]


def test_the_flame_examples_effect_fits_the_canvas_at_its_anchor():
    ex = next(e for e in EXAMPLES if e["id"] == "flame")
    base = _base_of(ex)
    brief = _cleaned(ex["brief"], base)
    flame_g = next(g for g in brief["graphics"] if g["name"] == "flame")
    assert flame_g["kind"] == "effect" and flame_g["anchor"] == "top" and flame_g["box"] == [-2.0, -4.0, 2.0, 0.5]
    assert [g["name"] for g in brief["graphics"]] == ["flame"]  # (the flame effect only, as its edit has)
    assert brief["parts"] == ["graphic:flame"] and (flame_g["from"], flame_g["to"]) == (10, 48)
    edit, _ = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
    _, fixes = motion_brief.apply_brief(edit, brief)
    assert not any("캔버스" in f for f in fixes), fixes


def test_the_brief_is_asked_short_and_low(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    monkeypatch.setenv("MOTION_AI_EFFORT", "high")        # (the make's settings are not the brief's)
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "20000")
    out = motion_ai.ask_brief("불꽃이 솟는 모션", catalog_rig.all_motions()["angry"], None, scope=["graphic"])
    kw = calls[0]
    # (room for a rich brief: 6 rows, 8 steps of many cells, 3 graphics; only what is used is paid for)
    assert motion_ai.BRIEF_EFFORT == "low" and motion_ai.BRIEF_MAX_TOKENS == 16000
    assert kw["max_tokens"] == 16000 and kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": motion_brief.BRIEF_SCHEMA}
    assert kw["system"] == motion_ai.brief_system_text()
    assert len(kw["system"]) < len(motion_ai.system_text()) / 2  # (the brief's own short system text)
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"
    assert "graphic" in _brief_text_sent(calls) and "불꽃이 솟는 모션" in _brief_text_sent(calls)
    assert out["brief"] == BRIEF and out["mode"] == "api"
    assert out["usage"] == {"inputTokens": 5200, "outputTokens": 3100, "costUsd": pytest.approx(0.0828)}


def test_a_brief_call_is_in_the_usage_record_as_a_make_is(monkeypatch):
    fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("배고파하는 모션", None, None)
    row = json.loads(Path(motion_ai.usage_path()).read_text().splitlines()[-1])
    assert row["mode"] == "api" and row["model"] == "claude-opus-5-5" and row["inputTokens"] == 5200
    assert row["date"] == date.today().isoformat() and "배고파" not in json.dumps(row, ensure_ascii=False)
    assert motion_ai.spent_today() == pytest.approx(0.0828)


def test_a_brief_cut_short_does_not_point_at_the_setting(monkeypatch):
    fake_anthropic(monkeypatch, edit=BRIEF, stop_reason="max_tokens")
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.ask_brief("배고파하는 모션", None, None)
    assert "잘렸" in str(e.value) and "최대 토큰" not in str(e.value)
    assert motion_ai.spent_today() > 0  # (paid for all the same)


def test_the_brief_through_claude_code(monkeypatch):
    for images in (None, [{"mediaType": "image/png", "data": PNG_B64}]):
        argv = fake_claude(monkeypatch, edit=BRIEF)
        out = motion_ai.ask_brief("불꽃", None, images)
        a = argv[0]
        assert json.loads(a[a.index("--json-schema") + 1]) == motion_brief.BRIEF_SCHEMA
        assert a[a.index("--effort") + 1] == "low" and a[a.index("--model") + 1] == "claude-opus-5-5"
        assert a[a.index("--system-prompt") + 1] == motion_ai.brief_system_text()
        assert a[a.index("--tools") + 1] == "" and "--strict-mcp-config" in a and "--safe-mode" in a
        assert out["brief"] == BRIEF and out["mode"] == "claude-code"
        assert out["usage"] == {"inputTokens": 7002, "outputTokens": 900, "costUsd": pytest.approx(0.0789)}
    row = json.loads(Path(motion_ai.usage_path()).read_text().splitlines()[-1])
    assert row["mode"] == "claude-code" and "불꽃" not in json.dumps(row, ensure_ascii=False)


def test_the_make_through_claude_code_still_asks_for_the_edit_layer(monkeypatch):
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None, brief=GOOD_BRIEF, scope=["mouth"])
    a = argv[0]
    assert json.loads(a[a.index("--json-schema") + 1]) == motion_edit.EDIT_SCHEMA
    assert a[a.index("--effort") + 1] == "high"
    assert motion_brief.brief_text(_cleaned(GOOD_BRIEF)) in fake_claude.runs[0]["input"]


def test_the_fake_connection_answers_each_examples_brief(monkeypatch):
    monkeypatch.setenv("MOTION_AI", "fake")
    angry = catalog_rig.all_motions()["angry"]
    out = motion_ai.ask_brief("아무 말", angry, None)
    assert motion_brief.clean_brief(out["brief"], angry)[0]["graphics"][0]["name"] == "flame"
    for ex in EXAMPLES:
        out = motion_ai.ask_brief(ex["request"], _base_of(ex), None)
        assert out == {"brief": ex["brief"], "mode": "fake", "usage": {"inputTokens": 0, "outputTokens": 0,
                                                                       "costUsd": 0.0}}, ex["id"]
    out["brief"]["rows"].append({"row": "body", "choices": []})  # (a copy: the example is not changed)
    assert motion_ai.ask_brief(EXAMPLES[-1]["request"], _base_of(EXAMPLES[-1]), None)["brief"] == EXAMPLES[-1]["brief"]
    assert not Path(motion_ai.usage_path()).exists()


def test_the_brief_system_text_has_only_what_a_brief_needs():
    t = motion_ai.brief_system_text()
    vocab = motion_edit.vocabulary()
    for ch in vocab["channels"]:
        assert ch["name"] in t
    for names in (vocab["marks"], vocab["effects"], vocab["gestures"], vocab["expressions"]):
        for name in names:
            assert name in t
    for anchor in motion_graphics.ANCHORS:
        assert f"{anchor}: {motion_ai.ANCHOR_ABOUT[anchor]}" in t
    for size in motion_brief.SIZES_IN_R:
        assert size in t and f"{motion_brief.size_target(size):.1f}" in t
    assert f"- {motion_brief.OWN}: {motion_brief.SIZE_TEXT[motion_brief.OWN]}" in t     # (as drawn: no number)
    for move in motion_brief.MOVES:
        assert move in t
    for part in motion_parts.FIXED:
        assert part in t
    assert "mark:<name>" in t and "graphic:<name>" in t
    assert f"{motion_edit.FRAMES[0]}..{motion_edit.FRAMES[1]}" in t
    assert str(motion_graphics.MAX_GRAPHICS) in t
    # (not the make's: no value ranges, no motion rules, no list of motions, no examples, no drawing rules)
    for left_out in ('"lo"', "face_span", "# The motion rules", "# New graphics", "# Examples", "Request:", "elbow"):
        assert left_out not in t
    for ex in EXAMPLES:
        assert ex["request"] not in t
    # (a brief only: the model makes no motion here)
    assert "brief" in t.lower() and "do not make the motion" in t.lower()
    assert len(t) < len(motion_ai.system_text()) / 2
    assert motion_ai.brief_system_text() == t


def test_the_brief_system_text_names_every_row_and_chip_and_how_to_fill_the_new_fields():
    t = motion_ai.brief_system_text()
    rows = t.split("# The rows and their chips", 1)[1].split("\n# ", 1)[0]
    for row, cs in motion_brief.CHOICES.items():
        assert row in t and all(c in t for c in cs)
        line = next(line for line in rows.splitlines() if line.startswith(f"- {row}: "))
        assert all(f"{c} ({v['label']})" in line for c, v in cs.items()), line
    for said in ('"impossible"', '"steps"', "only the rows the request and the chosen parts need", '"note"',
                 '"action"', '"feeling"', '"repeat"', '"extra"'):
        assert said in t, said
    # (the old form is gone: no timeline, no parts to write, no stretch of a graphic's own)
    assert "timeline" not in t and 'write exactly those' not in t and '"from", "to", and by its kind' not in t


def test_the_brief_system_text_is_the_same_both_ways_of_asking(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None)
    argv = fake_claude(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None)
    a = argv[0]
    assert calls[0]["system"] == a[a.index("--system-prompt") + 1] == motion_ai.brief_system_text()


def test_the_brief_request_has_the_request_the_style_the_scope_and_the_base():
    angry = catalog_rig.all_motions()["angry"]
    _, content = motion_ai.build_brief_messages("불꽃", angry, None, style="new", scope=["mouth", "graphic:flame"])
    assert [b["type"] for b in content] == ["text"]
    text = content[-1]["text"]
    assert text.startswith("The designer's request:\n불꽃") and "Style: new — " in text
    assert "Parts to change: mouth, graphic:flame" in text and "exactly" in text
    assert 'in "parts"' not in text   # (the brief has no parts to write: they are worked out of its rows)
    # (the parts that are no row of their own: an accent's mark is the accents row, a new graphic has none)
    line = next(x for x in text.splitlines() if x.startswith("Parts to change:"))
    accents = [f"mark:{u[1]}" for c in motion_brief.CHOICES["accents"].values() for u in c["uses"]]
    assert all(m in line for m in accents) and "accents row" in line
    assert '"graphic" and "graphic:<name>" are new graphics (no row)' in line
    assert "Base motion: angry" in text and f"{angry.frames} frames" in text
    assert "The brief to change" not in text
    _, content = motion_ai.build_brief_messages("불꽃", None, None)
    text = content[-1]["text"]
    assert "Style: reuse — " in text and "Parts to change: none chosen" in text
    assert "No base motion: make it from rest." in text


def test_the_brief_request_is_short_over_a_base_with_many_tracks():
    cry = catalog_rig.all_motions()["cry"]
    _, content = motion_ai.build_brief_messages("입은 웃게", cry, None)
    assert "Base motion: cry" in content[-1]["text"] and len(content[-1]["text"].encode()) < 1500


def test_the_brief_request_lists_the_bases_graphics():
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    base = motion_edit.build(edit, None, "u_b")
    _, content = motion_ai.build_brief_messages("더", base, None)
    assert "Its graphics: flame (top)" in content[-1]["text"]


def test_the_draft_briefs_to_change_goes_in_as_given():
    _, content = motion_ai.build_brief_messages("더 크게", None, None, previous_brief=GOOD_BRIEF)
    text = content[-1]["text"]
    head = "The brief to change (change only what the request asks; keep the rest as it is):\n"
    assert text.index("더 크게") < text.index(head) < text.index("Style:")
    assert json.loads(text.split(head, 1)[1].split("\n\n")[0]) == GOOD_BRIEF


def test_the_brief_request_takes_the_images_first():
    one = {"mediaType": "image/png", "data": PNG_B64}
    _, content = motion_ai.build_brief_messages("불꽃", None, [one, one])
    assert [b["type"] for b in content] == ["image", "image", "text"]
    assert "The attached 2 images are references only" in content[-1]["text"]


@pytest.mark.parametrize("kwargs, said", [
    ({"scope": ["toes"]}, "부위"), ({"scope": "mouth"}, "범위"), ({"scope": [3]}, "부위"),
    ({"previous_brief": ["not", "a", "dict"]}, "시안"), ({"style": "wild"}, "방식")])
def test_a_bad_brief_request_is_refused_before_calling(monkeypatch, kwargs, said):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    with pytest.raises(motion_ai.MotionAIError, match=said):
        motion_ai.ask_brief("불꽃", None, None, **kwargs)
    for request in ("   ", None):
        with pytest.raises(motion_ai.MotionAIError, match="요청"):
            motion_ai.ask_brief(request, None, None)
    assert calls == []


def test_the_brief_and_the_scope_go_with_the_make(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, brief=GOOD_BRIEF, scope=["mouth"])
    text = _brief_text_sent(calls)
    assert motion_brief.brief_text(_cleaned(GOOD_BRIEF)) in text and "reasons" in text and "mouth" in text
    assert "Follow the brief" in text and "Change only these parts: mouth." in text  # (the scope given wins)
    kw = calls[0]   # (the make's own schema, effort and tokens)
    assert kw["output_config"] == {"format": {"type": "json_schema", "schema": motion_edit.EDIT_SCHEMA},
                                   "effort": "high"} and kw["max_tokens"] == 32000
    assert kw["system"] == motion_ai.system_text()


def test_the_briefs_parts_are_the_scope_when_none_is_given(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, brief=GOOD_BRIEF)
    text = _brief_text_sent(calls)
    assert "Change only these parts: graphic:flame." in text and "reasons" in text


def test_the_scope_without_a_brief_goes_with_the_make(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("더 천천히", None, None, scope=["eyes", "mark:sigh"])
    text = _brief_text_sent(calls)
    assert "Change only these parts: eyes, mark:sigh." in text and "reasons" in text
    assert "Brief (the designer" not in text and "Follow the brief" not in text


def test_the_parts_a_brief_is_sent_with_are_not_read_its_rows_and_graphics_are(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, brief={**GOOD_BRIEF, "parts": []})
    text = _brief_text_sent(calls)
    assert "Follow the brief" in text and "Change only these parts: graphic:flame." in text


def test_a_make_with_no_brief_and_no_scope_asks_as_before(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None)
    text = _brief_text_sent(calls)
    assert "Brief" not in text and "reasons" not in text and "Change only" not in text
    system, content = motion_ai.build_messages("배고파하는 모션", None, None)
    assert text == content[-1]["text"] and system == calls[0]["system"]
    assert text == ("The designer's request:\n배고파하는 모션\n\nStyle: reuse — " + motion_ai.STYLE_TEXT["reuse"] +
                    "\n\nNo base motion: make it from rest.")


def test_the_make_is_told_what_reasons_are():
    t = motion_ai.system_text()
    assert '"reasons"' in t and "graphic:<name>" in t
    for part in motion_parts.FIXED:
        assert part in t


@pytest.mark.parametrize("kwargs", [{"brief": {"parts": 3}}, {"brief": "brief"},
                                    {"brief": {**GOOD_BRIEF, "graphics": [{}]}}, {"scope": ["toes"]},
                                    {"scope": "mouth"}])
def test_a_brief_or_scope_that_cannot_be_read_is_refused_before_calling(monkeypatch, kwargs):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    with pytest.raises(motion_ai.MotionAIError):
        motion_ai.generate("불꽃", None, None, **kwargs)
    assert calls == []


def test_a_brief_that_cannot_be_read_is_not_quoted_in_the_error(monkeypatch):
    # (the error goes in the job's message: the brief's values stay out of it)
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    for brief in ({**GOOD_BRIEF, "rows": [{"row": "SECRETROW", "choices": []}]},
                  {**GOOD_BRIEF, "note": "SECRETNOTE", "frames": "SECRET"}):
        with pytest.raises(motion_ai.MotionAIError) as e:
            motion_ai.generate("불꽃", None, None, brief=brief)
        assert "SECRET" not in str(e.value) and "지시서" in str(e.value)
    assert calls == []


# ---- the area (사용자 설정): told to the AI as one paragraph

AREA = {"anchor": "top", "box": [-1, -3, 1, 0]}
AREA_PLACE = "New graphics go inside this area: anchor top, box [-1, -3, 1, 0] in r (y down)."
AREA_PARAGRAPH = AREA_PLACE + " The parts it covers are the ones to change."   # (with scope parts)


def test_the_area_is_one_paragraph_of_the_brief_request():
    _, plain = motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"])
    system, content = motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"], area=AREA)
    text = content[-1]["text"]
    assert text.count(AREA_PARAGRAPH) == 1 and f"\n\n{AREA_PARAGRAPH}\n\n" in text
    assert text.replace(AREA_PARAGRAPH + "\n\n", "") == plain[-1]["text"]      # (nothing else differs)
    assert text.index("Parts to change") < text.index(AREA_PARAGRAPH) < text.index("No base motion")
    assert system == motion_ai.brief_system_text()
    # no area: the request as before, to the byte
    assert motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"], area=None)[1] == plain


def test_the_area_is_one_paragraph_of_the_make_request():
    base = catalog_rig.all_motions()["angry"]
    _, plain = motion_ai.build_messages("불꽃", base, None, scope=["eyes"])
    system, content = motion_ai.build_messages("불꽃", base, None, scope=["eyes"], area=AREA)
    text = content[-1]["text"]
    assert text.count(AREA_PARAGRAPH) == 1 and f"\n\n{AREA_PARAGRAPH}\n\n" in text
    assert text.replace(AREA_PARAGRAPH + "\n\n", "") == plain[-1]["text"]
    assert text.index(AREA_PARAGRAPH) < text.index("Change only these parts: eyes.") < text.index("Base motion")
    assert system == motion_ai.system_text()
    assert motion_ai.build_messages("불꽃", base, None, scope=["eyes"], area=None)[1] == plain
    # with a brief too (it has the area's box already: the paragraph is said all the same; the brief's parts are no
    # scope parts, so the area places the new graphics alone)
    _, content = motion_ai.build_messages("불꽃", None, None, brief=GOOD_BRIEF, area=AREA)
    assert content[-1]["text"].index("Follow the brief") < content[-1]["text"].index(AREA_PLACE)
    assert AREA_PARAGRAPH not in content[-1]["text"]


def test_with_no_scope_parts_the_area_places_the_new_graphics_alone():
    # (from scratch, or after 전체 다시: there are no parts to change, so the AI is not told the area's are)
    base = catalog_rig.all_motions()["angry"]
    for scope in (None, []):
        for _, content in (motion_ai.build_brief_messages("불꽃", None, None, scope=scope, area=AREA),
                           motion_ai.build_messages("불꽃", base, None, scope=scope, area=AREA),
                           motion_ai.build_messages("불꽃", None, None, scope=scope, area=AREA)):
            text = content[-1]["text"]
            assert f"\n\n{AREA_PLACE}\n\n" in text and "The parts it covers" not in text, text
    assert motion_brief.area_text(AREA) == AREA_PLACE
    assert motion_brief.area_text(AREA, scoped=True) == AREA_PARAGRAPH


def test_the_area_goes_with_the_brief_call_and_the_make(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None, scope=["eyes"], area=AREA)
    assert AREA_PARAGRAPH in _brief_text_sent(calls)
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None, area=AREA)
    assert AREA_PLACE in _brief_text_sent(calls) and AREA_PARAGRAPH not in _brief_text_sent(calls)
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, area=AREA)
    assert AREA_PLACE in _brief_text_sent(calls) and AREA_PARAGRAPH not in _brief_text_sent(calls)
    # a drawn area changes the request only; the call is the make's own
    assert calls[0]["system"] == motion_ai.system_text() and calls[0]["max_tokens"] == 32000


def test_a_request_with_no_area_is_the_same_as_before_the_area(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None, area=None)
    text = _brief_text_sent(calls)
    assert "inside this area" not in text
    assert text == motion_ai.build_brief_messages("불꽃", None, None)[1][-1]["text"]
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None, area=None)
    assert _brief_text_sent(calls) == ("The designer's request:\n배고파하는 모션\n\nStyle: reuse — " +
                                       motion_ai.STYLE_TEXT["reuse"] + "\n\nNo base motion: make it from rest.")


@pytest.mark.parametrize("area", [{"anchor": "chin", "box": [-1, -3, 1, 0]}, {"anchor": "top", "box": [1, -3, -1, 0]},
                                  {"anchor": "top", "box": "SECRETBOX"}, "SECRETAREA", []])
def test_an_area_that_cannot_be_read_is_refused_before_calling_and_not_quoted(monkeypatch, area):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    for ask in (lambda: motion_ai.ask_brief("불꽃", None, None, area=area),
                lambda: motion_ai.generate("불꽃", None, None, area=area)):
        with pytest.raises(motion_ai.MotionAIError) as e:
            ask()
        assert "영역" in str(e.value) and "SECRET" not in str(e.value) and "chin" not in str(e.value)
    assert calls == []


# ---- an existing mark brought in (기호 가져와서 고치기): told to the AI as one paragraph

def _mark_paragraph(mark, label, name, anchor):
    shapes = json.dumps(motion_graphics.reference()["marks"][mark]["shapes"], ensure_ascii=False)
    return (f'The designer brought the existing mark {label} in as the new graphic "{name}" (anchor {anchor}), '
            f"shapes: {shapes}. Change it as the request asks (colour, shape, move, when it shows); keep its name. "
            f'Do not also play the mark clip "{motion_brief.mark_clip(mark)}" in "marks": this graphic takes its place.')


MARK_PARAGRAPH = _mark_paragraph("anger", "빠직", "anger", "spot")


def test_the_mark_is_one_paragraph_of_the_brief_request():
    _, plain = motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"])
    system, content = motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"], mark="anger")
    text = content[-1]["text"]
    assert text.count(MARK_PARAGRAPH) == 1 and f"\n\n{MARK_PARAGRAPH}\n\n" in text
    assert text.replace(MARK_PARAGRAPH + "\n\n", "") == plain[-1]["text"]      # (nothing else differs)
    assert text.index("Parts to change") < text.index(MARK_PARAGRAPH) < text.index("No base motion")
    assert system == motion_ai.brief_system_text()
    # no mark: the request as before, to the byte
    assert motion_ai.build_brief_messages("불꽃", None, None, scope=["eyes"], mark=None)[1] == plain


def test_the_mark_is_one_paragraph_of_the_make_request():
    base = catalog_rig.all_motions()["angry"]
    _, plain = motion_ai.build_messages("불꽃", base, None, scope=["eyes"])
    system, content = motion_ai.build_messages("불꽃", base, None, scope=["eyes"], mark="anger")
    text = content[-1]["text"]
    assert text.count(MARK_PARAGRAPH) == 1 and f"\n\n{MARK_PARAGRAPH}\n\n" in text
    assert text.replace(MARK_PARAGRAPH + "\n\n", "") == plain[-1]["text"]
    assert text.index(MARK_PARAGRAPH) < text.index("Change only these parts: eyes.") < text.index("Base motion")
    assert system == motion_ai.system_text()
    assert motion_ai.build_messages("불꽃", base, None, scope=["eyes"], mark=None)[1] == plain
    # with a brief too: the paragraph follows the brief
    _, content = motion_ai.build_messages("불꽃", None, None, brief=GOOD_BRIEF, mark="anger")
    assert content[-1]["text"].index("Follow the brief") < content[-1]["text"].index(MARK_PARAGRAPH)


def test_the_mark_paragraph_names_the_mark_as_the_screen_does_and_its_anchor():
    _, content = motion_ai.build_brief_messages("불꽃", None, None, mark="star_a")
    assert _mark_paragraph("star_a", "도는 별", "star", "top") in content[-1]["text"]
    _, content = motion_ai.build_messages("불꽃", None, None, mark="sorry_drop")
    assert _mark_paragraph("sorry_drop", "큰 땀방울", "sorrydrop", "spot") in content[-1]["text"]


def test_a_mark_drawn_in_parts_is_told_to_be_changed_as_one_picture():
    for mark in ("thought", "swirl"):
        for _, content in (motion_ai.build_brief_messages("불꽃", None, None, mark=mark),
                           motion_ai.build_messages("불꽃", None, None, mark=mark)):
            assert content[-1]["text"].count(motion_brief.SPLIT_TEXT) == 1
    for _, content in (motion_ai.build_brief_messages("불꽃", None, None, mark="anger"),
                       motion_ai.build_messages("불꽃", None, None, mark="anger")):
        assert motion_brief.SPLIT_TEXT not in content[-1]["text"]


def test_the_mark_follows_the_area_in_the_request():
    area_paragraph = "New graphics go inside this area: anchor top, box [-1, -3, 1, 0] in r (y down)."
    for _, content in (motion_ai.build_brief_messages("불꽃", None, None, area=AREA, mark="anger"),
                       motion_ai.build_messages("불꽃", None, None, area=AREA, mark="anger")):
        text = content[-1]["text"]
        assert text.index(area_paragraph) < text.index(MARK_PARAGRAPH)
        assert f"{area_paragraph}\n\n{MARK_PARAGRAPH}\n\n" in text


def test_the_mark_goes_with_the_brief_call_and_the_make(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None, mark="anger")
    assert MARK_PARAGRAPH in _brief_text_sent(calls)
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("불꽃", None, None, mark="anger")
    assert MARK_PARAGRAPH in _brief_text_sent(calls)
    # a brought-in mark changes the request only; the call is the make's own
    assert calls[0]["system"] == motion_ai.system_text() and calls[0]["max_tokens"] == 32000


def test_a_request_with_no_mark_is_the_same_as_before_the_mark(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    motion_ai.ask_brief("불꽃", None, None, mark=None)
    text = _brief_text_sent(calls)
    assert "brought the existing mark" not in text
    assert text == motion_ai.build_brief_messages("불꽃", None, None)[1][-1]["text"]
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None, mark=None)
    assert _brief_text_sent(calls) == ("The designer's request:\n배고파하는 모션\n\nStyle: reuse — " +
                                       motion_ai.STYLE_TEXT["reuse"] + "\n\nNo base motion: make it from rest.")


@pytest.mark.parametrize("mark", ["SECRETMARK", "heartbeat", "", 3, ["anger"]])
def test_a_mark_that_cannot_be_read_is_refused_before_calling_and_not_quoted(monkeypatch, mark):
    calls = fake_anthropic(monkeypatch, edit=BRIEF)
    for ask in (lambda: motion_ai.ask_brief("불꽃", None, None, mark=mark),
                lambda: motion_ai.generate("불꽃", None, None, mark=mark)):
        with pytest.raises(motion_ai.MotionAIError) as e:
            ask()
        assert "기호" in str(e.value) and "SECRET" not in str(e.value) and "heartbeat" not in str(e.value)
    assert calls == []


# ---- the plan (연출안): asked first, each layer borrowed from a code motion; the make follows it

def _plan_with_comment():
    """The fire plan as the designer left it: a comment on the fire, the body removed, a way and a shape picked."""
    plan = motion_plan.clean_plan(copy.deepcopy(PLAN), angry())[0]
    fire = next(i for i in plan["items"] if i["id"] == "fire")
    fire["comment"] = "더 뾰족하게"
    next(i for i in plan["items"] if i["id"] == "body")["removed"] = True
    plan["asks"][0]["picked"] = "head_ring"
    plan["graphics"][0]["picked"] = 1
    return plan


PLAN_WITH_COMMENT = _plan_with_comment()


def _plan_example(example_id):
    return copy.deepcopy(next(e["plan"] for e in EXAMPLES if e["id"] == example_id))


def test_the_plan_question_lists_the_layers_and_asks_for_candidates():
    text = motion_ai.plan_system_text()
    assert "shy" in text and "candidates" in text and "plain Korean sentences" in text
    layers = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    listed = text.split("\n# The motions there are (", 1)[1].splitlines()[1:]
    assert len([line for line in listed if line.startswith("- ")]) == len(motion_plan.CODE_MOTIONS)
    for name in motion_plan.CODE_MOTIONS:
        m = layers[name]
        line = next(x for x in listed if x.startswith(f"- {name} ("))
        head = f"- {name} ({m['label']}, {m['frames']} frames, {', '.join(m['parts'])}): "
        assert line.startswith(head) and 0 < len(line) - len(head) <= motion_ai.ABOUT_MAX, line
    for said in ("the flow item has no options", "Keep every item id", "Answer each comment", motion_plan.SKIP,
                 motion_plan.SKIP_LABEL, motion_plan.NEW_SOURCE, '"multi": true', "pieces that must move apart",
                 "base", "Flat, as the marks"):
        assert said in text, said
    for anchor in motion_graphics.ANCHORS:
        assert f"{anchor}: {motion_ai.ANCHOR_ABOUT[anchor]}" in text
    for name in motion_ai.PROMPT_MARKS:
        assert f"  - {name} (" in text   # (the marks' shapes, to draw the candidates alike)
    # (a plan's own: not the make's rules, ranges or examples)
    for left_out in ('"lo"', "# The motion rules", "# Examples", "Request:"):
        assert left_out not in text
    assert motion_ai.plan_system_text() == text and len(text) < len(motion_ai.system_text())


def test_a_code_motions_line_is_cut_at_a_sentence_end_within_200_characters():
    about = motion_ai._about
    assert about("짧은 줄") == "짧은 줄" and about("**눈치**: 시선") == "눈치: 시선"
    long = "가" * 120 + ". " + "나" * 60 + ". " + "다" * 80
    assert about(long) == "가" * 120 + ". " + "나" * 60 + "."
    assert len(about(long)) <= motion_ai.ABOUT_MAX
    # (no sentence end past the first quarter: cut at a space, said with …)
    emoji = "😑. " + " ".join(["낱말"] * 120)
    cut = about(emoji)
    assert cut.endswith("…") and len(cut) <= motion_ai.ABOUT_MAX and cut.startswith("😑.")
    layers = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    for m in layers.values():
        assert 0 < len(about(m["about"])) <= motion_ai.ABOUT_MAX


def _schema_problems(schema, path="$"):
    """What the way motion_ai sends a schema (output_config.format json_schema, as given; claude -p --json-schema)
    holds a schema to: the keywords the API's structured outputs take and EDIT_SCHEMA already uses, every object
    closed (additionalProperties false) with its required ones among its properties, every array with items, every
    enum a list of distinct strings, nothing recursive ($ref) and no constraint the API does not take (minimum,
    maxLength, maxItems, pattern...)."""
    allowed = {"type", "properties", "required", "additionalProperties", "items", "enum", "description"}
    types = {"object", "array", "string", "integer", "number", "boolean"}
    out = []
    if not isinstance(schema, dict):
        return [f"{path}: not an object"]
    out += [f"{path}: keyword {k}" for k in set(schema) - allowed]
    if schema.get("type") not in types:
        out.append(f"{path}: type {schema.get('type')}")
    if "description" in schema and not isinstance(schema["description"], str):
        out.append(f"{path}: description")
    if "enum" in schema:
        e = schema["enum"]
        if not (isinstance(e, list) and e and all(isinstance(v, str) for v in e) and len(set(e)) == len(e)):
            out.append(f"{path}: enum")
    if schema.get("type") == "object":
        props = schema.get("properties")
        if not isinstance(props, dict) or not props:
            out.append(f"{path}: properties")
            props = {}
        if schema.get("additionalProperties") is not False:
            out.append(f"{path}: additionalProperties")
        req = schema.get("required", [])
        if not isinstance(req, list) or len(set(req)) != len(req) or not set(req) <= set(props):
            out.append(f"{path}: required")
        for k, v in props.items():
            out += _schema_problems(v, f"{path}.{k}")
    elif schema.get("type") == "array":
        out += _schema_problems(schema.get("items"), f"{path}[]")
    elif {"properties", "required", "additionalProperties", "items"} & set(schema):
        out.append(f"{path}: object keywords on a {schema.get('type')}")
    return out


def _optional(schema):
    """How many properties of a schema's objects are not required (the API limits how many a schema may have)."""
    n = 0
    if schema.get("type") == "object":
        n += len(set(schema["properties"]) - set(schema.get("required", [])))
        n += sum(_optional(v) for v in schema["properties"].values())
    elif schema.get("type") == "array":
        n += _optional(schema["items"])
    return n


def _schema_depth(schema):
    if schema.get("type") == "object":
        return 1 + max(_schema_depth(v) for v in schema["properties"].values())
    if schema.get("type") == "array":
        return 1 + _schema_depth(schema["items"])
    return 0


def test_the_plan_schema_is_of_the_form_the_api_takes():
    # (the schemas sent today pass the same check: it holds the plan's to what is known to be taken)
    for schema in (motion_edit.EDIT_SCHEMA, motion_brief.BRIEF_SCHEMA, motion_plan.PLAN_SCHEMA):
        assert _schema_problems(schema) == []
        assert json.loads(json.dumps(schema)) == schema   # (as claude -p is given it)
    # (every field required, as the brief's: none of the optional ones the API counts; the make's has some)
    assert _optional(motion_plan.PLAN_SCHEMA) == 0 == _optional(motion_brief.BRIEF_SCHEMA)
    # (deeper than the make's, which the API takes: noted so a deeper one is a choice, not an accident)
    assert _schema_depth(motion_edit.EDIT_SCHEMA) == 7 and _schema_depth(motion_plan.PLAN_SCHEMA) == 9
    enums = []

    def walk(s):
        enums.extend([len(s["enum"])] if "enum" in s else [])
        for v in (s.get("properties") or {}).values():
            walk(v)
        if "items" in s:
            walk(s["items"])
    walk(motion_plan.PLAN_SCHEMA)
    assert max(enums) == len(motion_plan.CODE_MOTIONS) + 1   # (the borrowed motion's: every code motion and "")


def test_the_plan_is_asked_with_its_own_text_schema_effort_and_tokens(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=_plan_example("flame"))
    monkeypatch.setenv("MOTION_AI_EFFORT", "high")        # (the make's settings are not the plan's)
    monkeypatch.setenv("MOTION_AI_MAX_TOKENS", "20000")
    out = motion_ai.ask_plan("불꽃이 솟는 모션", catalog_rig.all_motions()["angry"], None)
    kw = calls[0]
    assert motion_ai.PLAN_EFFORT == "medium" and motion_ai.PLAN_MAX_TOKENS == 24000
    assert kw["max_tokens"] == 24000 and kw["output_config"]["effort"] == "medium"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": motion_plan.PLAN_SCHEMA}
    assert kw["system"] == motion_ai.plan_system_text()
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"
    assert "불꽃이 솟는 모션" in _brief_text_sent(calls)
    assert out == {"plan": _plan_example("flame"), "mode": "api",
                   "usage": {"inputTokens": 5200, "outputTokens": 3100, "costUsd": pytest.approx(0.0828)}}
    row = json.loads(Path(motion_ai.usage_path()).read_text().splitlines()[-1])
    assert row["mode"] == "api" and row["inputTokens"] == 5200 and "불꽃" not in json.dumps(row, ensure_ascii=False)


def test_a_plan_cut_short_does_not_point_at_the_setting(monkeypatch):
    fake_anthropic(monkeypatch, edit=_plan_example("flame"), stop_reason="max_tokens")
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.ask_plan("불꽃", None, None)
    assert "잘렸" in str(e.value) and "최대 토큰" not in str(e.value)
    assert motion_ai.spent_today() > 0


def test_the_plan_through_claude_code(monkeypatch):
    for images in (None, [{"mediaType": "image/png", "data": PNG_B64}]):
        argv = fake_claude(monkeypatch, edit=_plan_example("hungry"))
        out = motion_ai.ask_plan("배고파", None, images)
        a = argv[0]
        assert json.loads(a[a.index("--json-schema") + 1]) == motion_plan.PLAN_SCHEMA
        assert a[a.index("--effort") + 1] == "medium"
        assert a[a.index("--system-prompt") + 1] == motion_ai.plan_system_text()
        assert all(flag in a for flag in motion_ai.CLAUDE_ISOLATION if flag)
        assert out["plan"] == _plan_example("hungry") and out["mode"] == "claude-code"
    row = json.loads(Path(motion_ai.usage_path()).read_text().splitlines()[-1])
    assert row["mode"] == "claude-code" and "배고파" not in json.dumps(row, ensure_ascii=False)


def test_the_fake_connection_answers_the_examples_plans(monkeypatch):
    monkeypatch.setenv("MOTION_AI", "fake")
    angry_ = catalog_rig.all_motions()["angry"]
    assert motion_ai.ask_plan("아무 말", angry_, None)["plan"] == _plan_example("flame")   # (the same base)
    assert motion_ai.ask_plan("아무 말", None, None)["plan"] == _plan_example("hungry")
    cry = catalog_rig.all_motions()["cry"]   # (an example with no plan: the first plan)
    assert motion_ai.ask_plan("슬픈데 웃는 모습", cry, None)["plan"] == _plan_example("hungry")
    assert not Path(motion_ai.usage_path()).exists()


def test_the_examples_plans_clean_with_nothing_to_fix_and_are_the_edits_shapes():
    planned = [e for e in EXAMPLES if "plan" in e]
    assert [e["id"] for e in planned] == ["hungry", "flame"]
    for ex in planned:
        base = _base_of(ex)
        assert set(ex["plan"]) == set(motion_plan.PLAN_SCHEMA["properties"]), ex["id"]   # (the AI's form)
        plan, fixes = motion_plan.clean_plan(copy.deepcopy(ex["plan"]), base)
        assert fixes == [] and motion_plan.plan_block(plan, None) == "", (ex["id"], fixes)
        assert plan["frames"] == ex["edit"]["frames"]
        assert all(not m or m in motion_plan.CODE_MOTIONS for m in (i["source"]["motion"] for i in plan["items"]))
        edit, _ = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
        fixes = []
        assert motion_plan.lock_shapes(edit, plan, fixes) == edit and fixes == []   # (its edit draws the shape)


def test_the_plan_request_has_the_request_the_style_the_scope_and_the_base_with_its_layers():
    angry_ = catalog_rig.all_motions()["angry"]
    system, content = motion_ai.build_plan_messages("불꽃", angry_, None, style="new", scope=["mouth", "graphic"])
    assert system == motion_ai.plan_system_text() and [b["type"] for b in content] == ["text"]
    text = content[-1]["text"]
    assert text.startswith("The designer's request:\n불꽃") and "Style: new — " in text
    assert "Parts to change: mouth, graphic (the designer's choice" in text
    assert "Base motion: angry (화남" in text and "60 frames" in text and '"base" true' in text
    assert "It already moves: " + ", ".join(sorted(motion_plan.base_parts(angry_))) in text
    assert "What it does: " + motion_ai._about(motion_ai._layers()["angry"]["about"]) in text
    assert "The plan to refine" not in text and "bone " not in text   # (no tracks: a plan needs none)
    text = motion_ai.build_plan_messages("불꽃", None, None)[1][-1]["text"]
    assert "Style: reuse — " in text and "Parts to change: none chosen" in text
    assert text.endswith("No base motion: make it from rest.")
    one = {"mediaType": "image/png", "data": PNG_B64}
    content = motion_ai.build_plan_messages("불꽃", None, [one, one], area=AREA, mark="anger")[1]
    assert [b["type"] for b in content] == ["image", "image", "text"]
    assert AREA_PLACE in content[-1]["text"] and MARK_PARAGRAPH in content[-1]["text"]


def test_a_refine_sends_the_previous_plan_with_its_comments():
    msgs = motion_ai.build_plan_messages("불꽃", None, [], previous_plan=PLAN_WITH_COMMENT)
    assert "더 뾰족하게" in json.dumps(msgs, ensure_ascii=False)
    text = msgs[1][-1]["text"]
    head = "The plan to refine:\n"
    assert text.index("불꽃") < text.index(head) < text.index(motion_ai.REFINE_TEXT) < text.index("Style:")
    sent = json.loads(text.split(head, 1)[1].split("\n", 1)[0])
    items = {i["id"]: i for i in sent["items"]}
    assert items["fire"]["comment"] == "더 뾰족하게" and items["body"]["removed"] is True
    assert sent["asks"][0]["picked"] == "head_ring" and sent["graphics"][0]["picked"] == 1
    # (its shapes in the answer's form, to be kept as they are)
    shape = sent["graphics"][0]["candidates"][0]["pieces"][0]["shapes"][0]
    assert set(shape) == {"type", "d", "cx", "cy", "rx", "ry", "paint", "color", "width", "opacity"}
    for said in ("keep every item id", "rewrite only the items with a comment", "answer each comment"):
        assert said in motion_ai.REFINE_TEXT


def test_a_plan_to_refine_that_cannot_be_read_is_refused_before_calling_and_not_quoted(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=_plan_example("flame"))
    for bad in (["not", "a", "plan"], {**PLAN_WITH_COMMENT, "read": 3, "frames": "SECRET"},
                {**PLAN_WITH_COMMENT, "items": [{"id": "SECRET"}]}):
        with pytest.raises(motion_ai.MotionAIError) as e:
            motion_ai.ask_plan("불꽃", None, None, previous_plan=bad)
        assert "연출안" in str(e.value) and "SECRET" not in str(e.value)
    assert calls == []


def test_a_make_from_a_plan_carries_the_borrowed_tracks_and_the_lock():
    msgs = motion_ai.build_messages("불꽃", angry(), [], plan=PLAN)
    blob = json.dumps(msgs, ensure_ascii=False)
    assert "Borrowed layer: surprised" in blob and "add keys only" in blob
    text = msgs[1][-1]["text"]
    plan = motion_plan.clean_plan(copy.deepcopy(PLAN), angry())[0]
    assert motion_plan.plan_text(plan) + "\n" + motion_ai.FOLLOW_PLAN in text
    assert "Borrowed layer: surprised body" in text and motion_ai.borrowed_summary("surprised", ["body"]) in text
    assert f"{motion_ai.LOCK_TEXT} (rocketfire" in text
    assert text.index(motion_ai.FOLLOW_PLAN) < text.index("Borrowed layer") < text.index(motion_ai.LOCK_TEXT) \
        < text.index("Base motion: angry")
    assert "Follow the brief" not in text and "Change only" not in text
    assert msgs[0] == motion_ai.system_text()


def test_a_removed_layer_is_not_borrowed_and_a_removed_graphic_is_not_locked():
    plan = copy.deepcopy(PLAN_WITH_COMMENT)
    next(i for i in plan["items"] if i["id"] == "fire")["removed"] = True
    text = motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"]
    assert "Borrowed layer: " not in text and motion_ai.LOCK_TEXT not in text


def _borrowed_blocks(text):
    """The "Borrowed layer" blocks of a make's text, each its lines."""
    return [b.splitlines() for b in text.split("\n\n") if b.startswith("Borrowed layer: ")]


def _plan_borrowing(*items):
    """The fire plan (cleaned, over angry) with its items' sources and states set: (id, motion, parts or None (as
    they are), removed)."""
    plan = motion_plan.clean_plan(copy.deepcopy(PLAN), angry())[0]
    by_id = {i["id"]: i for i in plan["items"]}
    for iid, motion, parts, removed in items:
        by_id[iid]["source"] = {"motion": motion, "text": "「놀람」 모션처럼 빠르게 바뀝니다."}
        if parts is not None:
            by_id[iid]["parts"] = parts
        by_id[iid]["removed"] = removed
    return plan


def test_a_flow_borrowing_a_motion_gets_its_rhythm_and_no_tracks():
    plan = _plan_borrowing(("flow", "surprised", None, False), ("body", "", None, False))
    text = motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"]
    blocks = _borrowed_blocks(text)
    assert blocks == [["Borrowed layer: surprised rhythm (for the layer \"흐름\"):",
                       motion_ai.borrowed_head("surprised")]]
    assert "face_span [" in blocks[0][1] and "60 frames" in blocks[0][1] and "no tracks" in blocks[0][1]
    assert "Borrowed from surprised (놀람" in blocks[0][1]
    with pytest.raises(ValueError):
        motion_ai.borrowed_head("import:abc")


def test_a_removed_layers_parts_and_the_marks_are_never_borrowed():
    # (the face is removed; the body borrows surprised's body, face and exclaim mark: only its body is told)
    plan = _plan_borrowing(("face", "", ["eyes", "brows", "mouth", "cheeks"], True),
                           ("body", "surprised", ["body", "eyes", "brows", "mouth", "mark:exclaim"], False))
    text = motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"]
    blocks = _borrowed_blocks(text)
    assert [b[0] for b in blocks] == ["Borrowed layer: surprised body (for the layer \"몸 · 팔\"):"]
    assert blocks[0][1:] == motion_ai.borrowed_summary("surprised", ["body"]).splitlines()
    for gone in ("shapes of lids", "shapes of mouth", "shapes of brows", "exclaim"):
        assert not any(gone in line for b in blocks for line in b), gone
    # (a layer whose parts are all left out borrows nothing)
    plan = _plan_borrowing(("face", "", None, True), ("body", "surprised", ["eyes", "mark:exclaim"], False))
    assert _borrowed_blocks(motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"]) == []


def test_a_track_borrowed_by_two_layers_is_told_once():
    plan = _plan_borrowing(("face", "shy", ["eyes", "cheeks"], False), ("body", "shy", ["cheeks", "body"], False))
    plan["items"][1]["base"] = False   # (the face is the designer's here, not the base's)
    blocks = _borrowed_blocks(motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"])
    heads = [b[0].split(" (for")[0] for b in blocks]
    assert heads == ["Borrowed layer: shy eyes, cheeks", "Borrowed layer: shy body"]
    lines = [line for b in blocks for line in b[2:]]
    assert len(lines) == len(set(lines)) and any("cheeks" in line for line in blocks[0])
    assert not any("cheeks" in line for line in blocks[1])
    # (a second flow-like layer of the same motion: its rhythm once)
    plan = _plan_borrowing(("flow", "shy", None, False), ("anger_mark", "shy", [], False), ("body", "", None, False))
    blocks = _borrowed_blocks(motion_ai.build_messages("불꽃", angry(), [], plan=plan)[1][-1]["text"])
    assert [b[0].split(" (for")[0] for b in blocks] == ["Borrowed layer: shy rhythm"]


def test_a_make_follows_a_brief_or_a_plan_not_both(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    with pytest.raises(ValueError):
        motion_ai.build_messages("불꽃", None, None, brief=GOOD_BRIEF, plan=PLAN)
    with pytest.raises(ValueError):
        motion_ai.generate("불꽃", None, None, brief=GOOD_BRIEF, plan=PLAN)
    assert calls == []


def test_a_make_with_a_plan_asks_for_the_edit_layer_as_a_make_does(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("flame"))
    motion_ai.generate("불꽃", angry(), None, plan=_plan_example("flame"))
    kw = calls[0]
    assert kw["output_config"] == {"format": {"type": "json_schema", "schema": motion_edit.EDIT_SCHEMA},
                                   "effort": "high"} and kw["max_tokens"] == 32000
    assert "Plan (the designer has settled these" in _brief_text_sent(calls)


def test_a_plan_that_cannot_be_read_is_refused_before_the_make_and_not_quoted(monkeypatch):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    for bad in ("plan", {**PLAN, "items": [{**PLAN["items"][2], "source": {"motion": "SECRET", "text": ""}}]}):
        with pytest.raises(motion_ai.MotionAIError) as e:
            motion_ai.generate("불꽃", angry(), None, plan=bad)
        assert "연출안" in str(e.value) and "SECRET" not in str(e.value)
    assert calls == []


@pytest.mark.parametrize("kwargs, said", [
    ({"mark": "SECRETMARK"}, "기호"), ({"area": {"anchor": "SECRET"}}, "영역"), ({"scope": ["toes"]}, "부위"),
    ({"style": "wild"}, "방식")])
def test_a_bad_plan_request_is_refused_before_calling_and_not_quoted(monkeypatch, kwargs, said):
    calls = fake_anthropic(monkeypatch, edit=_plan_example("flame"))
    with pytest.raises(motion_ai.MotionAIError, match=said) as e:
        motion_ai.ask_plan("불꽃", None, None, **kwargs)
    assert "SECRET" not in str(e.value)
    for request in ("   ", None):
        with pytest.raises(motion_ai.MotionAIError, match="요청"):
            motion_ai.ask_plan(request, None, None)
    assert calls == []
