"""The studio page's 릴리즈 tab: the cards of the motions tagged 릴리즈, the format (Lottie or 데이터) and its button, the
note that says why a release did not start or did not go (and stays till it is closed) and the notice that says where it
went (catalog/studio/package.js `releasePicked`, tests/viewer_release.js drives the page in Chrome).
The server it talks to is the real one (tools/studio_server.py, its pieces from the store the equivalence tests made, its
output folder and the items it releases the test's own: AVATAR_OUTPUT_DIR, AVATAR_RELEASE_ITEMS)."""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

import catalog_rig
import lottie_release as release
import user_motions
from rig_model import Motion
from test_equivalence import SELECTIONS, store  # noqa: F401 - the generated store fixture
from test_viewer import CHROME, ROOT, run_server

pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")

RELEASE_TITLE = "고른 모션을 모든 인상과 모든 아이템으로 내보냅니다. 지금 편집 중인 조합과 상관없습니다"
BAR = ["lottie", "data", "btn-release-picked"]
FOLDER = re.compile(r"output/\d{4}-\d{2}-\d{2}_\d{2}")
CHECK, START = "/api/lottie-release/check", "/api/lottie-release"
# (the page the studio is opened on is one avatar, the face2 set: a release is of every item, whatever this avatar wears)
PAGE_SELECTION = SELECTIONS["face2"]
RELEASED = "outfit"  # (the set whose items the server releases here: a handful, not the 395 of a real release)
EMOJI_SLOT = "emoji"  # (and one item it only lists as not released: the emoji are no parts)
UNMADE_HAIR = ("hair", "hair002")  # (an item the module's store has made nothing of: a release has pieces to make for it)
# the toasts that say to read the note (the reason stays in the note: a toast is gone in 1.8 s)
FAILED_TOAST = "Lottie 릴리즈를 하지 못했습니다. 이유는 위 안내를 보세요"
NOT_STARTED_TOAST = "Lottie 릴리즈를 시작하지 못했습니다. 이유는 위 안내를 보세요"
LOST_PROGRESS = ("진행 상태를 받지 못했습니다. 릴리즈는 서버에서 계속 돌 수 있습니다. "
                 "끝나도 저장 알림이 뜨지 않으니 잠시 뒤 출력 폴더를 확인해 주세요.")


class Served:
    def __init__(self, url, root):
        self.url, self.root = url, root  # (root: the folder holding the server's output/ and its reveal log)
        self.reveal_log = root / "reveal.jsonl"

    def check(self, motions):
        """What POST api/lottie-release/check says of the motions, asked of the server straight."""
        req = urllib.request.Request(self.url.rsplit("/", 1)[0] + CHECK, data=json.dumps({"motions": motions}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as answer:
            return json.loads(answer.read())


def user_motions_folder(root):
    """A folder with two motions a designer made: u_x (엑스) tagged 릴리즈 (a Lottie 릴리즈 does not make those yet) and u_y
    (와이) left 테스트, which the 릴리즈 tab does not list; and talk tagged 테스트 (a code motion: not listed either)."""
    folder = root / "user_motions"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(user_motions, "USER_MOTIONS_DIR", folder)
        user_motions.save("u_x", "엑스", "동작", Motion("u_x", 30, 30), {}, "", None, release=True)
        user_motions.save("u_y", "와이", "동작", Motion("u_y", 30, 30), {}, "", None)
        user_motions.set_code_stage("talk", "test")
    return folder


@pytest.fixture(scope="module")
def served(store, catalog, tmp_path_factory):  # noqa: F811
    root = tmp_path_factory.mktemp("release_page")
    items = [*catalog.selected_items(SELECTIONS[RELEASED]), (EMOJI_SLOT, catalog.slots[EMOJI_SLOT]["items"][0]["id"])]
    env = {"AVATAR_OUTPUT_DIR": str(root / "output"), "AVATAR_REVEAL_LOG": str(root / "reveal.jsonl"),
           "AVATAR_USER_MOTIONS_DIR": str(user_motions_folder(root)),
           "AVATAR_RELEASE_ITEMS": ",".join(f"{slot}/{item}" for slot, item in items)}
    for url in run_server(store, env):
        yield Served(url, root)


def press(url, motions, selection=PAGE_SELECTION, **env):
    """What tests/viewer_release.js prints when it picks the motions and presses 「Lottie 릴리즈」 (env: the script's
    RELEASE_* switches, its header says what each does)."""
    env = {**os.environ, **{key: str(value) for key, value in env.items()}}
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_release.js"), url, json.dumps(selection), *motions],
                          capture_output=True, text=True, cwd=ROOT, env=env)
    assert done.returncode == 0, done.stderr[-1500:]  # (the script's own error, not only that it failed)
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def wave_and_smile(served):
    """Two motions picked, 「Lottie 릴리즈」 pressed and its confirmation cancelled: the bar before and after the pick."""
    return press(served.url, ["wave", "smile"], RELEASE_CONFIRM="cancel")


def label(name):
    return catalog_rig.motion_labels()[name][1]


def test_the_tab_lists_the_motions_tagged_release_all_picked(wave_and_smile):
    """The cards are of the motions tagged 릴리즈 (the code's but talk, tagged 테스트; the designer's u_x, not u_y), each
    picked as it comes."""
    shown = wave_and_smile
    code = [n for n in catalog_rig.motion_labels() if not n.startswith("u_")]
    listed = shown["listed"]
    assert "u_x" in listed and "u_y" not in listed and "talk" not in listed, listed
    assert set(listed) == {*code, "u_x"} - {"talk"}, listed
    assert shown["pickedAtFirst"] == listed


def test_the_release_button_is_off_without_a_pick(wave_and_smile):
    shown = wave_and_smile
    # the format chips (Lottie pressed at first) and the button
    assert shown["bar"] == BAR
    assert shown["opened"]["format"] == [{"format": "lottie", "pressed": "true"}, {"format": "data", "pressed": "false"}]
    n = len(shown["listed"])
    assert shown["opened"]["release"] == {"text": "릴리즈", "disabled": True, "title": RELEASE_TITLE}, shown["opened"]
    assert shown["opened"]["count"] == f"0/{n}개 선택" and shown["opened"]["all"] == {"checked": False, "indeterminate": False}
    # pressed with nothing picked: nothing is asked of the server, no note
    assert shown["unpicked"] == {"requests": 0, "note": {"hidden": True}}, shown["unpicked"]
    # a pick opens it, and it says how many are picked
    assert shown["picked"]["release"] == {"text": "릴리즈 (2)", "disabled": False, "title": RELEASE_TITLE}, shown["picked"]
    assert shown["picked"]["count"] == f"2/{n}개 선택" and shown["picked"]["all"] == {"checked": False, "indeterminate": True}


def test_a_blocked_motion_starts_nothing_and_says_why(served):
    """think (an arm comes in front of the body) is picked with smile: the note says so for think alone and nothing goes to
    the server but the check, so smile does not go alone. The note stays till the next press, which hides it."""
    shown = press(served.url, ["think", "smile"], RELEASE_CONFIRM="cancel", RELEASE_UNPICK="think")
    first = shown["afterFirst"]
    assert first["note"]["hidden"] is False
    assert first["note"]["text"] == "\n".join([
        "Lottie 릴리즈를 시작하지 않았습니다. 아래 모션은 릴리즈할 수 없습니다.",
        f"- {label('think')} (think): {release.BLOCKED_ARM_FRONT}",
        "선택에서 빼고 다시 눌러 주세요."]), first["note"]
    assert "몸 앞으로 오는 팔" in first["note"]["text"] and "smile" not in first["note"]["text"]
    # (the check only: no job, and no confirmation asked of the person)
    assert first["requests"] == 1
    assert shown["requests"][0] == {"method": "POST", "path": CHECK, "body": {"motions": ["think", "smile"]}}
    # think taken out and the button pressed again: the note is gone, smile can go (confirmed: cancelled here) and still no job
    assert shown["note"]["hidden"] is True
    assert [r["path"] for r in shown["requests"]] == [CHECK, CHECK], shown["requests"]
    assert shown["requests"][1]["body"] == {"motions": ["smile"]}
    assert len(shown["confirms"]) == 1 and shown["notice"] == [] and shown["after"]["disabled"] is False


def test_a_designers_motion_is_listed_after_the_blocked_ones_and_the_note_closes(served):
    """A motion a designer made (unsupported for now) is told after the blocked one, whatever the order they were picked in;
    the note's ✕ closes it."""
    shown = press(served.url, ["u_x", "think", "wave"], RELEASE_CLOSE=1)
    assert shown["note"]["text"] == "\n".join([
        "Lottie 릴리즈를 시작하지 않았습니다. 아래 모션은 릴리즈할 수 없습니다.",
        f"- {label('think')} (think): {release.BLOCKED_ARM_FRONT}",
        f"- 엑스 (u_x): {release.UNSUPPORTED_USER_MOTION}",
        "선택에서 빼고 다시 눌러 주세요."]), shown["note"]
    assert [r["path"] for r in shown["requests"]] == [CHECK] and shown["confirms"] == []  # (wave does not go alone)
    assert shown["noteClosed"] == {"hidden": True}


def test_a_possible_motion_is_released_and_the_notice_says_where(served):
    """smile is confirmed (how many motions and items, how many of them need generating, how long), the job is asked for and its progress is told on the button
    as the server words it, and the notice says where the release went: the dated folder, with the release in it. The page is
    on another avatar than the items released. (The first two progress answers are made up, "생성 3/10" and "조립 2/10", and the
    button is pressed once more while the first is held: the page asks the server once.)"""
    made = served.check(["smile"])
    shown = press(served.url, ["smile"], RELEASE_FAKE_POLLS=2)
    assert [(r["method"], r["path"]) for r in shown["requests"]] == [("POST", CHECK), ("POST", START)], shown["requests"]
    assert [r["body"] for r in shown["requests"]] == [{"motions": ["smile"]}] * 2
    assert shown["extraPress"] == {"requests": 0}, shown["extraPress"]
    # the confirmation: the motions, the items made and how many of them need generating (none: the store has every piece
    # of these, so it says there is nothing to make and no minutes), the ones that are only listed
    assert len(shown["confirms"]) == 1
    ask = shown["confirms"][0]
    assert made["toGenerate"] == 0, made
    assert "모션 1개" in ask and f"모든 아이템 {made['items']}개(이 중 생성이 필요한 아이템 0개)" in ask, ask
    assert "생성은 필요 없고 목록과 파일만 만듭니다" in ask and "몇 분" not in ask, ask
    assert made["unsupportedItems"] == 1, made  # (the emoji: listed, not made)
    assert f"릴리즈하지 않는 아이템 1개는 목록에 적기만 합니다" in ask, ask
    # the button: shut while it goes, saying the server's own words of how far it is (never a bar that goes back to 0)
    going = [step for step in shown["trail"] if step["text"].startswith("Lottie 릴리즈 중 · ")]
    assert [step["text"] for step in going][:3] == ["Lottie 릴리즈 중 · 대기 중", "Lottie 릴리즈 중 · 생성 3/10",
                                                    "Lottie 릴리즈 중 · 조립 2/10"], shown["trail"]
    assert all(step["disabled"] for step in going), going
    assert all(re.fullmatch(r"Lottie 릴리즈 중 · (대기 중|시작|(생성|조립) \d+/\d+)", step["text"]) for step in going), going
    assert shown["polls"] >= 3
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]
    # the notice: what was saved and where (the dated folder: the release's folder is in it)
    assert len(shown["notice"]) == 1
    notice = shown["notice"][0]
    assert notice["text"] == "Lottie 릴리즈 1개 모션을 저장했습니다", notice
    assert FOLDER.fullmatch(notice["path"]), notice
    folder = served.root / notice["path"]
    listing = json.loads((folder / "lottie-release" / "release.json").read_text(encoding="utf-8"))
    assert [m["name"] for m in listing["motions"]] == ["smile"]
    assert {r["slot"]: r["status"] for r in listing["items"]}[EMOJI_SLOT] == "unsupported"  # (listed, as the confirmation said)
    assert shown["note"]["hidden"] is True and not shown["toast"].startswith("Lottie 릴리즈를 하지 못했습니다")
    # pressed, the notice has the server open that folder (the one POST api/export/reveal takes), the bar goes
    assert shown["revealed"] == {"status": 200, "bars": 0}, shown["revealed"]
    assert [json.loads(line) for line in served.reveal_log.read_text().splitlines()] == [["open", str(folder)]]


def test_the_notice_counts_the_items_that_could_not_be_made_not_the_failures(served):
    """Items whose pieces could not be made are in the release's `failed` once for each motion: the notice says how many items
    (3 failures of 2 items: two), and how many motions the release has. (The job is made up by the script, no release is made.)"""
    failed = [{"slot": "hair", "item": "hair001", "motion": "smile", "error": "x"},
              {"slot": "hair", "item": "hair001", "motion": "wave", "error": "x"},
              {"slot": "top", "item": "top002", "motion": "smile", "error": "x"}]
    shown = press(served.url, ["smile", "wave"], RELEASE_FAKE_FAILED=json.dumps(failed))
    assert [r["path"] for r in shown["requests"]] == [CHECK, START], shown["requests"]
    assert shown["notice"] == [{"text": "Lottie 릴리즈 2개 모션을 저장했습니다 (생성 못 한 아이템 2개)",
                                "path": "output/2020-01-01_01"}], shown["notice"]
    assert shown["after"]["disabled"] is False and shown["toast"] == ""


def test_a_release_the_server_refuses_says_why_in_the_note(served):
    """The server answers 409 (a release is going): the note says why in the server's words, the toast only says to read it,
    the button is as it was, and there is no notice. (The 409 is made up by the script: the server's own is in
    tests/test_lottie_release_server.py.)"""
    error = "이미 Lottie 릴리즈를 만들고 있습니다. 끝난 뒤에 다시 해 주세요."
    shown = press(served.url, ["smile"], RELEASE_FAIL=409, RELEASE_FAIL_ERROR=error)
    assert [r["path"] for r in shown["requests"]] == [CHECK, START], shown["requests"]  # (asked for, refused)
    assert shown["note"] == {"hidden": False, "text": f"Lottie 릴리즈를 하지 못했습니다: {error}"}, shown["note"]
    assert shown["toast"] == FAILED_TOAST and error not in shown["toast"], shown["toast"]
    assert shown["notice"] == []
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]


def test_the_note_of_a_failed_release_stays_after_the_toast_is_gone(served):
    """A person who waited minutes for a release looks at the screen after the toast (1.8 s) has gone: the reason is still in
    the note then, and the toast is not showing."""
    error = "이미 Lottie 릴리즈를 만들고 있습니다. 끝난 뒤에 다시 해 주세요."
    shown = press(served.url, ["smile"], RELEASE_FAIL=409, RELEASE_FAIL_ERROR=error, RELEASE_LATER=2300)
    assert shown["toastOn"] is True, shown  # (showing when the press was over)
    assert shown["later"]["toastOn"] is False, shown["later"]  # (gone 2.3 s on)
    assert shown["later"]["note"] == {"hidden": False, "text": f"Lottie 릴리즈를 하지 못했습니다: {error}"}, shown["later"]


def test_a_release_that_fails_says_why_in_the_note(store, tmp_path):  # noqa: F811
    """The job fails (its folder cannot be made: the output folder is below a file): the note says why, once, with no second
    「실패」, the toast only says to read it, the button is as it was and there is no notice. A real server, its output path
    under a file."""
    blocker = tmp_path / "file"
    blocker.write_text("not a folder")
    env = {"AVATAR_OUTPUT_DIR": str(blocker / "output"), "AVATAR_RELEASE_ITEMS": "hair/hair001,top/top002"}
    for url in run_server(store, env):
        shown = press(url, ["smile"])
    assert [r["path"] for r in shown["requests"]] == [CHECK, START], shown["requests"]
    assert shown["note"]["hidden"] is False
    assert shown["note"]["text"].startswith("Lottie 릴리즈를 하지 못했습니다: 내보내기 폴더("), shown["note"]
    assert "실패:" not in shown["note"]["text"]
    assert shown["toast"] == FAILED_TOAST, shown["toast"]
    assert shown["notice"] == []
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]


def test_losing_the_progress_does_not_say_the_release_failed(served):
    """The progress cannot be asked for (the job may still run on the server and write the folder): the note says that,
    and that no notice will come, in words of its own (not 「하지 못했습니다」); the button is as it was."""
    shown = press(served.url, ["smile"], RELEASE_POLL_FAIL=500, RELEASE_FAIL_ERROR="서버가 응답하지 않습니다")
    assert [r["path"] for r in shown["requests"]] == [CHECK, START], shown["requests"]
    assert shown["note"] == {"hidden": False, "text": LOST_PROGRESS}, shown["note"]
    assert "하지 못했습니다" not in shown["note"]["text"] and "하지 못했습니다" not in shown["toast"], shown
    assert shown["toast"] and shown["notice"] == []
    assert shown["polls"] == 1  # (asked once: it does not go on asking a server that does not answer)
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]


@pytest.mark.parametrize("fails", ["400", "abort"])
def test_a_check_that_fails_says_the_release_did_not_start(served, fails):
    """The check itself fails (a 400 for a name it cannot read, a network error before there is a job): the note says the
    release did not start and why; nothing else is asked of the server."""
    error = "motions: 모션 이름(영문 · 숫자 · _ · -, 64자까지)이어야 합니다"
    shown = press(served.url, ["smile"], RELEASE_CHECK_FAIL=fails, RELEASE_FAIL_ERROR=error)
    assert [r["path"] for r in shown["requests"]] == [CHECK], shown["requests"]
    assert shown["note"]["hidden"] is False
    reason = error if fails == "400" else "Failed to fetch"  # (a refused request reads so in Chrome)
    assert shown["note"]["text"] == f"Lottie 릴리즈를 시작하지 못했습니다: {reason}", shown["note"]
    assert shown["toast"] == NOT_STARTED_TOAST and shown["notice"] == [] and shown["confirms"] == [], shown
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]


@pytest.mark.parametrize("broken", ["render", "manifest"])
def test_a_page_that_fails_after_the_release_was_saved_does_not_call_it_a_failure(served, broken):
    """The release is saved and its notice shown; then the cards cannot be drawn again (renderMotion) or the pieces cannot be
    read again (refreshManifest): that is written to the console, not told as a release that failed. (The job is made up.)"""
    shown = press(served.url, ["smile"], RELEASE_FAKE_FAILED="[]", RELEASE_BREAK=broken)
    assert shown["notice"] == [{"text": "Lottie 릴리즈 1개 모션을 저장했습니다", "path": "output/2020-01-01_01"}], shown["notice"]
    assert shown["note"]["hidden"] is True and "하지 못했습니다" not in shown["toast"], shown
    assert shown["after"] == {"text": "릴리즈 (1)", "disabled": False, "title": RELEASE_TITLE}, shown["after"]
    assert any(f"{broken} broke" in line for line in shown["consoleErrors"]), shown["consoleErrors"]  # (not silent)


def test_the_confirmation_counts_the_items_that_need_generating(store, tmp_path):  # noqa: F811
    """One item of the two released has nothing made in the store: the confirmation says how many items, how many of them need
    generating, and that it takes minutes (cancelled: nothing is made)."""
    env = {"AVATAR_OUTPUT_DIR": str(tmp_path / "output"),
           "AVATAR_RELEASE_ITEMS": f"hair/hair001,{'/'.join(UNMADE_HAIR)}"}
    for url in run_server(store, env):
        shown = press(url, ["smile"], RELEASE_CONFIRM="cancel")
    assert [r["path"] for r in shown["requests"]] == [CHECK], shown["requests"]
    assert len(shown["confirms"]) == 1
    ask = shown["confirms"][0]
    assert "모션 1개" in ask and "모든 아이템 2개(이 중 생성이 필요한 아이템 1개)" in ask, ask
    assert "몇 분 걸립니다" in ask and "생성은 필요 없고" not in ask, ask


def test_a_data_release_asks_for_every_items_data_and_says_where(served):
    """데이터 pressed: the confirmation says what it makes, the job asked for is every item's data of the picked motions, and
    the notice says how many motions went and which were left out. (The job is made up by the script: the server's own is in
    tests/test_data_export_server.py.)"""
    left = [{"motion": "smile", "reason": "엔진이 아직 재생하지 못합니다"}]
    shown = press(served.url, ["smile", "wave"], RELEASE_FORMAT="data", RELEASE_FAKE_FAILED=json.dumps(left))
    assert shown["opened"]["format"] == [{"format": "lottie", "pressed": "false"}, {"format": "data", "pressed": "true"}]
    assert shown["requests"] == [{"method": "POST", "path": "/api/export/data",
                                  "body": {"all": True, "motions": ["smile", "wave"]}}], shown["requests"]
    assert len(shown["confirms"]) == 1 and "데이터 릴리즈를 시작할까요?" in shown["confirms"][0], shown["confirms"]
    assert shown["notice"] == [{"text": f"데이터 릴리즈 1개 모션을 저장했습니다 (엔진이 아직 재생하지 못하는 모션 1개는 뺐습니다: {label('smile')})",
                                "path": "output/2020-01-01_01"}], shown["notice"]
    assert shown["note"]["hidden"] is True and shown["after"]["disabled"] is False
