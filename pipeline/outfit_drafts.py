"""시안: a designer's top or bottom, uploaded as an SVG before the admin has it (the 아이템 tab's 「+ SVG 올리기」).

outfit_drafts/<slot>9NN/ (not in git; app_paths.data_path) keeps draft.json {"slot", "name", "confirmed"?: the version
확정 (nothing of the draft changes then), "adopted"?: the catalog's item it became (반영)} and a folder a version
uploaded, v1, v2, ...: drawing.svg (as uploaded, byte for byte: what the admin is given in the end), items.json (it made
parts v2) and found.json (what the checks found), both by tools/pose_rig_lab/draft.py, or error.txt when it failed;
notes.json is what the designer said of its pictures (note), parts.json the pieces they changed (set_parts).
The drawing comes from outside: clean_svg takes only plain shapes in plain paint, and refuses the rest saying why.
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import regions
from app_paths import data_path

ROOT = Path(__file__).resolve().parent.parent
SLOTS = {"top": "상의", "bottom": "하의", "shoes": "신발", "socks": "양말"}
FEET = ("shoes", "socks")  # drawn from the front, taken as they are (tools/pose_rig_lab/foot_drafts.py): no pieces to mend
FIRST, LAST = 901, 999  # the catalog's own numbers are far under these
KEY = re.compile(r"(top|bottom|shoes|socks)9\d\d")
ITEM = re.compile(r"(top|bottom|setup|shoes|socks|spitem)[0-8]\d\d")  # an outfit of the catalog: looked at and given memos here as a draft is
WHOLE = {"setup": "셋업", "spitem": "스페셜"}  # worn alone, each in a list of its own
V2_LIST = ROOT / "catalog" / "rig_test" / "v2_items.json"  # (build.py: those the page has)
MAX_SVG = 1 << 20
MAX_NAME = 40
MAX_MEMO = 1000
# where a top or a bottom is on the canvas: the catalog's tops begin at y 131-156, its bottoms at 171-182, all round x 100
MIDDLE, OFF, WAIST, HIGHEST, LOWEST = 100, 5, 165, 125, 190
WORN = re.compile(r"(top|bottom|shoes)/[a-z]+\d{3}|")
NS = "{http://www.w3.org/2000/svg}"
SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
TAGS = SHAPES | {"svg", "g", "defs", "clipPath", "title", "desc"}
PAINT = {"fill", "stroke"}
NUMBERS = {"x", "y", "width", "height", "rx", "ry", "cx", "cy", "r", "x1", "y1", "x2", "y2", "fill-opacity",
           "stroke-opacity", "opacity", "stroke-width", "stroke-miterlimit"}
WORDS = {"fill-rule", "clip-rule", "stroke-linecap", "stroke-linejoin"}
COLOUR = re.compile(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|none|black|white")
WHY = {"mask": "마스크", "filter": "효과(그림자 · 흐림)", "image": "이미지", "text": "글자(윤곽선으로 바꿔 주세요)",
       "linearGradient": "그라데이션", "radialGradient": "그라데이션", "style": "<style>", "use": "심볼(<use>)",
       "pattern": "패턴 채우기"}
# the findings shown (볼 곳): bigger than what the outfits looked at and kept still have (the whole check of 2026-12-25);
# one with no size, and those not named here (끊김, 무늬 빠짐, the combinations'), always
BIG = {"꺾임": ("off", 0.75), "안쪽 꺾임": ("off", 0.75), "틈": ("area", 0.5), "조각": ("area", 0.5),
       "피부 비침": ("length", 6.0), "맨다리 틈": ("length", 2.0), "턱": ("length", 99), "각진 곡선": ("corners", 99)}
SAYS = {"꺾임": "가장자리가 꺾여 보입니다", "안쪽 꺾임": "옷 안쪽 선이 꺾여 보입니다", "틈": "조각 사이로 배경이 보입니다",
        "조각": "작은 조각이 떨어져 보입니다", "끊김": "몸이나 팔이 끊겨 보입니다", "맨살 선": "맨살 위에 없던 선이 보입니다",
        "피부 비침": "옷 가장자리로 살이 가늘게 보입니다", "맨다리 틈": "맨다리에 가는 틈이 보입니다",
        "무늬 빠짐": "그림에 있던 무늬가 줄었습니다", "허리 틈": "상의와 하의 사이로 배경이 보입니다",
        "신발 틈": "신발과 다리 사이로 배경이 보입니다", "상의 조각": "상의가 하의 옆으로 가늘게 나옵니다",
        "하의 조각": "하의가 상의나 다리 옆으로 가늘게 나옵니다", "신발 조각": "신발이 바지 옆으로 가늘게 나옵니다",
        "살 조각": "살이 하의 옆으로 가늘게 나옵니다", "배 위 하의": "하의가 배 위로 뾰족하게 올라옵니다",
        "팔 비침": "뒤에 있는 팔이 하의 사이로 보입니다", "옆선 턱": "옆선이 계단처럼 꺾입니다(그렇게 그린 것이면 괜찮습니다)"}
_lock = threading.Lock()
_going = set()  # (key, v) queued or being made by this server


def folder():
    return Path(os.environ.get("AVATAR_OUTFIT_DRAFTS_DIR") or data_path("outfit_drafts"))


def _number(v):
    return re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?(px)?", v.strip(), re.I) is not None


def _whole(el):
    """Whether a rect covers the whole drawing."""
    def of(k):
        v = el.get(k, "0")
        return float(v.strip().removesuffix("px")) if _number(v) else 0.0
    return of("x") <= 0 and of("y") <= 0 and of("width") >= 200 and of("height") >= 280


def clean_svg(text):
    """An uploaded drawing looked over: ValueError (Korean) when it is not plain shapes in plain paint on the 200 × 280
    canvas. Nothing in it is changed."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("SVG 파일이 비어 있습니다")
    if len(text.encode()) > MAX_SVG:
        raise ValueError("SVG 파일은 1 MB까지 올릴 수 있습니다")
    if re.search(r"<!(DOCTYPE|ENTITY)|<\?(?!xml\s)", text, re.I):
        raise ValueError("SVG에 쓸 수 없는 선언(DOCTYPE · ENTITY)이 있습니다. Figma에서 다시 내보내 주세요")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("SVG 파일을 읽을 수 없습니다. 파일이 깨졌는지 확인해 주세요") from None
    if root.tag != NS + "svg":
        raise ValueError("SVG 파일이 아닙니다")
    box = re.split(r"[\s,]+", (root.get("viewBox") or f"0 0 {root.get('width')} {root.get('height')}").strip())
    if [v.removesuffix("px") for v in box] != ["0", "0", "200", "280"]:
        raise ValueError(f"캔버스 크기는 200 × 280이어야 합니다 (지금 {' '.join(box[2:])})")
    clips, bad, shapes, points = set(), [], 0, 0
    cuts = {id(el) for clip in root.iter(NS + "clipPath") for el in clip}
    for el in root.iter():
        tag = el.tag.removeprefix(NS) if isinstance(el.tag, str) else "?"
        if tag not in TAGS:
            bad.append(WHY.get(tag, f"<{tag.split('}')[-1][:20]}>"))
            continue
        if tag == "clipPath":  # (Figma's own round a whole frame: it cuts nothing)
            inside = list(el)
            if len(inside) != 1 or inside[0].tag != NS + "rect" or not _whole(inside[0]) or inside[0].get("transform"):
                bad.append("클리핑(clipPath)")
            clips.add(el.get("id"))
        for k, v in el.attrib.items():
            if k in PAINT:
                ok = COLOUR.fullmatch(v.strip()) is not None
                if "url(" in v:
                    bad.append("그라데이션")
                    continue
            elif k in NUMBERS:
                ok = _number(v)
            elif k in WORDS:
                ok = re.fullmatch(r"[a-z-]+", v) is not None
            elif k == "d":
                ok = re.fullmatch(r"[\sMmLlHhVvCcSsQqTtAaZz0-9eE.,+-]*", v) is not None
                points += len(re.findall(r"\d+\.?\d*|\.\d+", v)) // 6  # (a curve's three points: about one to an anchor)
            elif k == "points":
                ok = re.fullmatch(r"[\s0-9eE.,+-]*", v) is not None
            elif k == "transform":
                ok = re.fullmatch(r"[\sa-zA-Z0-9.,()+-]*", v) is not None
            elif k == "clip-path":
                ok = re.fullmatch(r"url\(#[\w-]+\)", v) is not None
            elif k == "id":
                ok = not re.search(r"[<>&\"']", v)
            else:
                ok = (tag, k) in {("svg", "viewBox"), ("svg", "version"), ("svg", "preserveAspectRatio")}
            if not ok:
                bad.append(f"{k.split('}')[-1][:24]} 속성")
        if tag in SHAPES and id(el) not in cuts:
            shapes += 1
            if tag == "rect" and _whole(el) and el.get("fill", "none") != "none":
                bad.append("캔버스를 다 덮는 배경 사각형")
    used = {m for el in root.iter() for m in re.findall(r"#([\w-]+)", el.get("clip-path") or "")}
    if used - clips:
        bad.append("클리핑(clipPath)")
    if bad:
        raise ValueError("쓸 수 없는 것이 들어 있습니다: " + ", ".join(dict.fromkeys(bad)) + ". 빼고 다시 올려 주세요")
    if not shapes:
        raise ValueError("SVG에 그려진 모양이 없습니다")
    if points > regions.HEAVY_POINTS:
        raise ValueError(f"꼭짓점이 너무 많습니다(약 {points}개, 최대 {regions.HEAVY_POINTS}개). 점을 줄여 주세요")
    return text


def clean_name(name):
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"이름은 1~{MAX_NAME}자여야 합니다")
    return name


def _dir(key):
    """A draft's folder; ValueError when there is none (its key names a folder: only one of ours)."""
    path = folder() / key if isinstance(key, str) and KEY.fullmatch(key) else None
    if path is None or not (path / "draft.json").is_file():
        raise ValueError("그 시안이 없습니다")
    return path


def _item(key):
    """The folder of a catalog's outfit's memos (made with its first), None when the key is not one; ValueError when it
    has no parts v2."""
    if not (isinstance(key, str) and ITEM.fullmatch(key)):
        return None
    if f"{key[:-3]}/{key}" not in json.loads(V2_LIST.read_text()):
        raise ValueError("파츠 v2로 바꾸지 않은 옷입니다")
    return folder() / "catalog" / key


def item_memos():
    """GET /api/outfit-drafts/items: {"top/top001": how many memos}, the catalog's outfits with one."""
    return {f"{p.parent.name[:-3]}/{p.parent.name}": n for p in sorted((folder() / "catalog").glob("*/notes.json"))
            if (n := len(json.loads(p.read_text())))}


def _info(path):
    return json.loads((path / "draft.json").read_text())


def _open(path):
    """The draft may still be changed: ValueError when it is 확정."""
    if _info(path).get("confirmed"):
        raise ValueError("확정한 시안입니다. 바꾸려면 먼저 「확정 풀기」를 눌러 주세요")


def _versions(path):
    return sorted(int(p.name[1:]) for p in path.glob("v*") if re.fullmatch(r"v\d+", p.name) and (p / "drawing.svg").is_file())


def _fits(slot, svg):
    """A drawing that cannot be worn refused as it comes: ValueError saying what to do."""
    if slot in FEET:
        sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
        import foot_drafts
        foot_drafts.feet(slot, svg)
        return
    import splitting
    from svg_flatten import flatten
    boxes, both = [], False
    try:
        for p in flatten(svg)[0]:
            fill, line = (p[k] != "none" and float(p[f"{k}-opacity"]) * float(p["opacity"]) > 0 for k in ("fill", "stroke"))
            line = line and float(p["stroke-width"]) > 0
            both = both or (fill and line)
            if fill or line:
                boxes.append(splitting._to_pathops(p["d"], None, (0, 0)).bounds)
    except Exception:  # noqa: BLE001 - path data clean_svg let through (it looks at its characters alone)
        raise ValueError("SVG의 모양을 읽을 수 없습니다. Figma에서 다시 내보내 주세요") from None
    if both:  # (not cut at the arms, and its line lost: splitting.split_part, parts_v2.drawn_paths)
        raise ValueError("면에 외곽선(stroke)이 함께 있는 모양은 팔 · 다리로 나눌 수 없습니다. "
                         "Figma에서 그 외곽선을 Outline stroke로 바꾸거나 지우고 다시 올려 주세요")
    if not boxes:
        raise ValueError("SVG에 보이는 모양이 없습니다")
    left, top, right = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes)
    if (top >= WAIST) != (slot == "bottom"):
        other = "하의" if slot == "top" else "상의"
        raise ValueError(f"{SLOTS[slot]} 자리에 그려져 있지 않습니다. {other}라면 {other} 목록에서 올리고, "
                         f"{SLOTS[slot]}라면 「기본 대기」 자세의 몸에 맞춰 다시 올려 주세요")
    if abs((left + right) / 2 - MIDDLE) > OFF or not HIGHEST <= top <= LOWEST:
        raise ValueError("옷의 자리가 몸과 어긋나 있습니다. 200 × 280 프레임에서 「기본 대기」 자세의 몸에 맞춰 놓고 다시 올려 주세요")


def add(body):
    """POST /api/outfit-drafts {"slot", "name", "svg"} (a new one) or {"key", "svg"} (its next version)
    -> (key, version): to be made by make."""
    body = body if isinstance(body, dict) else {}
    svg = clean_svg(body.get("svg"))
    with _lock:
        if body.get("key") is not None:
            path = _dir(body["key"])
            _open(path)
            _fits(_info(path)["slot"], svg)
        else:
            slot = body.get("slot")
            if slot not in SLOTS:
                raise ValueError("상의 · 하의 · 신발 · 양말만 올릴 수 있습니다")
            name = clean_name(body.get("name"))
            _fits(slot, svg)
            taken = {p.name[:len(slot) + 3] for at in (folder(), folder() / ".trash") if at.is_dir() for p in at.iterdir()}
            free = next((n for n in range(FIRST, LAST + 1) if f"{slot}{n}" not in taken), None)
            if free is None:
                raise ValueError("시안이 너무 많습니다. 쓰지 않는 시안을 지워 주세요")
            path = folder() / f"{slot}{free}"
            path.mkdir(parents=True)
            (path / "draft.json").write_text(json.dumps({"slot": slot, "name": name}, ensure_ascii=False))
        v = max(_versions(path), default=0) + 1
        (path / f"v{v}").mkdir()
        (path / f"v{v}" / "drawing.svg").write_text(svg, encoding="utf-8", newline="")
        _going.add((path.name, v))
    return path.name, v


def again(body):
    """POST /api/outfit-drafts/again {"key", "v"}: a version whose making failed or was cut off -> (key, version)."""
    body = body if isinstance(body, dict) else {}
    path, v = _dir(body.get("key")), body.get("v")
    with _lock:
        _open(path)
        if v not in _versions(path):
            raise ValueError("그 버전이 없습니다")
        if (path.name, v) in _going:
            raise ValueError("이미 점검하고 있습니다")
        at = path / f"v{v}"
        if (at / "error.txt").is_file():  # (made anew; else its pieces stay, so those changed still fit them)
            (at / "items.json").unlink(missing_ok=True)
            (at / "error.txt").unlink()
        (at / "found.json").unlink(missing_ok=True)
        _going.add((path.name, v))
    return path.name, v


def make(key, v, progress, popen=subprocess.Popen):
    """A version made parts v2 and checked, by tools/pose_rig_lab/draft.py in a process of its own. What went wrong is
    kept beside it (error.txt), and raised."""
    at = _dir(key) / f"v{v}"
    try:
        progress(0, 2, "움직이는 조각으로 바꾸는 중")
        proc = popen([sys.executable, str(ROOT / "tools" / "pose_rig_lab" / "draft.py"),
                      f"{json.loads((at.parent / 'draft.json').read_text())['slot']}/{key}", str(at / "drawing.svg"), str(at)],
                     cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for line in proc.stdout:
            if line.strip() == "converted":
                progress(1, 2, "모든 포즈에서 점검하는 중")
        err = proc.stderr.read()
        if proc.wait():
            print(f"[시안] {key} v{v}: exit {proc.returncode}\n{err[-4000:]}", file=sys.stderr, flush=True)  # (for the developer)
            raise RuntimeError(f"이 그림을 {SLOTS[key.rstrip('0123456789')]}로 입히지 못했습니다. 「기본 대기」 자세의 몸에 맞춰 그렸는지 확인하고 다시 올려 주세요")
        progress(2, 2, "점검 완료")
    except Exception as e:
        if at.is_dir():
            (at / "error.txt").write_text(str(e))
        raise
    finally:
        with _lock:
            _going.discard((key, v))


def places(found):
    """The findings shown, one a pose and what is worn with it: [{"pose", "with", "at": [[x, y], ...], "says": [...],
    "also": the other poses it shows in}]. A step in the side is there in most poses, drawn so or not: once."""
    out, step = {}, None
    for f in found:
        size, least = BIG.get(f["kind"], (None, 0))
        if size and (f.get(size) or 0) < least:
            continue
        other = f.get("with") or f.get("bottom")
        if f["kind"] == "옆선 턱":
            step = step or (f["pose"], other or "")
            if step[0] != f["pose"]:
                also = out[step].setdefault("also", [])
                if f["pose"] not in also:
                    also.append(f["pose"])
                continue
        spot = out.setdefault((f["pose"], other or ""), {"pose": f["pose"], "with": other or "", "at": [], "says": []})
        spot["at"].append(f["at"])
        says = SAYS.get(f["kind"], f["kind"])
        if says not in spot["says"]:
            spot["says"].append(says)
    return list(out.values())


def _kept(at, name, none):
    return json.loads((at / name).read_text()) if (at / name).is_file() else none


def _write(at, name, data):
    (at / f"{name}.new").write_text(json.dumps(data, ensure_ascii=False))
    os.replace(at / f"{name}.new", at / name)


def _notes(at, spots):
    """The version's notes; one said fine is so only for what the checks said there then (a piece changed since may have
    brought something else)."""
    says = {(p["pose"], p["with"]): set(p["says"]) for p in spots}
    return [{**n, "ok": n["ok"] and says.get((n["pose"], n["with"]), set()) <= set(n["says"])}
            for n in _kept(at, "notes.json", [])]


def set_parts(key, v, item, pieces):
    """POST /api/outfit-drafts/parts {"key", "v", "item", "pieces"}: the pieces of a version the designer changed ({index:
    override}, checked by studio_server.clean_part_override; {}: as converted), to be checked again -> all of them."""
    path = _dir(key)
    if not isinstance(item, str) or key[:-3] in FEET or not re.fullmatch(rf"{key[:-3]}/{key}(#half|#orig)?", item):
        raise ValueError("이 시안의 조각이 아닙니다")
    with _lock:
        _open(path)
        if v not in _versions(path):
            raise ValueError("그 버전이 없습니다")
        if (key, v) in _going:
            raise ValueError("점검이 끝난 뒤에 저장할 수 있습니다")
        parts = {**_kept(path / f"v{v}", "parts.json", {}), item: pieces}
        parts = {k: p for k, p in parts.items() if p}
        _write(path / f"v{v}", "parts.json", parts)
    return parts


def note(body):
    """POST /api/outfit-drafts/note {"key", "v", "pose", "with", "ok"?: bool, "memo"?: text ("" takes it away), "worn"?}: what
    the designer says of one picture (a pose and what its finding was worn with, "" for none): that it is fine as it is, a
    memo for the developer (worn: the bottom or top on in the picture then) -> {"notes": the version's}."""
    body = body if isinstance(body, dict) else {}
    of_item = _item(body.get("key"))
    path, v, pose, other, worn = of_item or _dir(body.get("key")), body.get("v"), body.get("pose"), body.get("with"), body.get("worn", "")
    if not of_item and v not in _versions(path):
        raise ValueError("그 버전이 없습니다")
    if not (isinstance(pose, str) and re.fullmatch(r"[^\x00-\x1f<>]{1,60}", pose)):
        raise ValueError("그 포즈가 없습니다")
    if not all(isinstance(x, str) and WORN.fullmatch(x) for x in (other, worn)):
        raise ValueError("같이 입은 옷을 알 수 없습니다")
    ok, memo = body.get("ok"), body.get("memo")
    if ok not in (None, True, False) or (of_item and ok is not None) or not (memo is None or isinstance(memo, str)):
        raise ValueError("저장할 내용이 없습니다")
    if memo and len(memo.strip()) > MAX_MEMO:
        raise ValueError(f"메모는 {MAX_MEMO}자까지 쓸 수 있습니다")
    at = of_item or path / f"v{v}"
    with _lock:
        at.mkdir(parents=True, exist_ok=True)
        if ok is not None:
            _open(path)
        notes = _kept(at, "notes.json", [])
        one = next((n for n in notes if (n["pose"], n["with"]) == (pose, other)), None)
        if one is None:
            one = {"pose": pose, "with": other, "ok": False, "says": [], "memo": "", "worn": ""}
            notes.append(one)
        if ok is not None:
            one.update(ok=ok, says=[s for p in _spots(at) if (p["pose"], p["with"]) == (pose, other) for s in p["says"]])
        if memo is not None:
            one.update(memo=memo.strip(), worn=worn)
        notes = [n for n in notes if n["ok"] or n["memo"]]
        if len(notes) > 200:
            raise ValueError("메모가 너무 많습니다")
        _write(at, "notes.json", notes)
    return {"notes": _notes(at, _spots(at))}


def _memos(path):
    """[(version, note)] of the draft's memos, the newest version first."""
    return [(v, n) for v in reversed(_versions(path)) for n in _kept(path / f"v{v}", "notes.json", []) if n["memo"]]


def memo_file(key):
    """GET /api/outfit-drafts/memos?key=<key>: (name, zip) for a developer: 메모.md (each memo with its picture, what the
    checks said there and where) and the drawings of the versions it is about; a catalog's outfit's: 메모.md alone."""
    of_item = _item(key)
    if of_item:
        import catalog_store
        notes = _kept(of_item, "notes.json", [])
        if not notes:
            raise ValueError("내보낼 메모가 없습니다")
        out = [f"# 카탈로그 옷 메모: {key} (카탈로그 {catalog_store.active_name()})", "",
               "디자이너가 파츠 v2 옷을 포즈에 입혀 보고 남긴 메모다.",
               f"같은 그림을 보려면 스튜디오의 아이템 → {WHOLE.get(key[:-3], '의상')}에서 {key}을(를) 고르고 「포즈별 보기 · 메모」를 누른다.",
               "고친 조각은 `tools/pose_rig_lab/part_overrides.json`에 있다. 설명은 `docs/parts-v2.md`의 「조각 고치기」에 있다."]
        for n in notes:
            out += ["", f"## {n['pose']}", "", f"- 같이 입은 것: {n['with'] or n['worn'] or ('한 벌' if key[:-3] in WHOLE else '샘플')}",
                    "- 메모:", "", *(f"  > {line}" for line in n["memo"].splitlines())]
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("메모.md", "\n".join(out) + "\n")
        return f"memo_{key}.zip", data.getvalue()
    path = _dir(key)
    info, memos = _info(path), _memos(path)
    if not memos:
        raise ValueError("내보낼 메모가 없습니다")
    out = [f"# 시안 메모: {info['name']} ({SLOTS[info['slot']]})", "",
           "디자이너가 올린 SVG를 포즈에 입혀 보고 남긴 메모다. 좌표는 200 × 280 캔버스 기준이다.",
           "같은 그림을 보려면 스튜디오의 아이템 → 의상에서 아래 SVG를 올린다. 설명은 `docs/parts-v2.md`의 「시안」에 있다."]
    for v, n in memos:
        spot = next((p for p in _spots(path / f"v{v}") if (p["pose"], p["with"]) == (n["pose"], n["with"])), None)
        out += ["", f"## v{v} · {n['pose']}", "", f"- 그림: `v{v}.svg`", f"- 같이 입은 것: {n['with'] or n['worn'] or '샘플'}"]
        if _kept(path / f"v{v}", "parts.json", {}):
            out.append(f"- 디자이너가 고친 조각: `v{v}_parts.json` (`part_overrides.json`과 같은 모양)")
        if spot:
            out.append(f"- 점검: {', '.join(spot['says'])} (위치 {', '.join(f'({x:g}, {y:g})' for x, y in spot['at'])})")
        out += ["- 메모:", "", *(f"  > {line}" for line in n["memo"].splitlines())]
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("메모.md", "\n".join(out) + "\n")
        for v in {v for v, _ in memos}:
            z.write(path / f"v{v}" / "drawing.svg", f"v{v}.svg")
            if _kept(path / f"v{v}", "parts.json", {}):
                z.write(path / f"v{v}" / "parts.json", f"v{v}_parts.json")
    return f"memo_{path.name}.zip", data.getvalue()


def _spots(at):
    return places(_kept(at, "found.json", []))


def _state(key, at, v):
    """making (this server is at it), failed (why), ready, or stopped (the server was turned off meanwhile)."""
    if (key, v) in _going:
        return "making", ""
    if (at / "error.txt").is_file():
        return "failed", (at / "error.txt").read_text()
    return ("ready", "") if (at / "found.json").is_file() else ("stopped", "")


def read(key, v=None):
    """GET /api/outfit-drafts/<key>?v=<version>: one version (the newest when none is said), with its pieces;
    a catalog's outfit ("catalog": its pieces are the page's own): its memos."""
    of_item = _item(key)
    if of_item:
        notes = _kept(of_item, "notes.json", [])
        return {"key": key, "id": f"{key[:-3]}/{key}", "slot": key[:-3], "name": key, "v": 1, "versions": [1], "state": "ready",
                "catalog": True, "items": [], "parts": {}, "places": [], "notes": notes, "memos": len(notes)}
    path = _dir(key)
    versions = _versions(path)
    v = versions[-1] if v is None else v
    if v not in versions:
        raise ValueError("그 버전이 없습니다")
    info, at = _info(path), path / f"v{v}"
    state, why = _state(key, at, v)
    spots = _spots(at) if state == "ready" else []
    svg, notes = (at / "drawing.svg").read_text(encoding="utf-8"), _notes(at, spots)
    fine = {(n["pose"], n["with"]) for n in notes if n["ok"]}
    confirmed, adopted = info.get("confirmed"), info.get("adopted")
    return {"key": key, "id": f"{info['slot']}/{key}", "slot": info["slot"], "name": info["name"], "v": v,
            "versions": versions, "state": state, "error": why, "svg": svg,
            "items": _kept(at, "items.json", []), "places": spots, "parts": _kept(at, "parts.json", {}),
            "count": sum((p["pose"], p["with"]) not in fine for p in spots), "confirmed": confirmed, "adopted": adopted,
            "match": in_catalog(info["slot"], svg) if confirmed == v and not adopted else [],
            "notes": notes, "memos": len(_memos(path)),
            "created": time.strftime("%Y-%m-%d %H:%M", time.localtime((at / "drawing.svg").stat().st_mtime))}


def saved():
    """GET /api/outfit-drafts: each draft's version 확정, else its newest, without its pieces; the newest draft first."""
    out = []
    for path in folder().glob("*9??"):
        try:
            one = read(path.name, _info(path).get("confirmed"))
            out.append({k: x for k, x in one.items() if k not in ("items", "places", "notes", "parts")})
        except (ValueError, OSError, KeyError, IndexError):
            continue  # (not one of ours, or half written)
    return sorted(out, key=lambda d: d["created"], reverse=True)


def _same(svg):
    """A drawing's text to be compared: a mark at its start, line ends and space round it aside."""
    return svg.lstrip("\ufeff").replace("\r\n", "\n").strip()


def in_catalog(slot, svg):
    """The items of the catalog in use drawn by the very same SVG (the admin keeps the file as it was given)."""
    import catalog_store
    from catalog_model import Catalog
    if catalog_store.active() is None:
        return []
    cat, out = Catalog(), []
    for item in cat.slots.get(slot, {}).get("items", []):
        layers = cat.item_layers(slot, item["id"])
        if len(layers) == 1 and layers[0].svg.is_file() and _same(layers[0].svg.read_text(encoding="utf-8")) == _same(svg):
            out.append(item["id"])
    return out


def _set_info(path, **what):
    _write(path, "draft.json", {k: x for k, x in {**_info(path), **what}.items() if x is not None})


def confirm(body):
    """POST /api/outfit-drafts/confirm {"key", "v", "on"}: the version 확정 (checked, nothing left to look at), or taken back
    -> read's {"confirmed"}."""
    body = body if isinstance(body, dict) else {}
    path, v, on = _dir(body.get("key")), body.get("v"), body.get("on")
    if not isinstance(on, bool):
        raise ValueError("on: true나 false")
    with _lock:
        if _info(path).get("adopted"):
            raise ValueError("이미 카탈로그 옷에 반영한 시안입니다")
        if on:
            _open(path)
            one = read(path.name, v)
            if one["state"] != "ready" or any(k == path.name for k, _ in _going):
                raise ValueError("점검이 끝난 뒤에 확정할 수 있습니다")
            if one["count"]:
                raise ValueError(f"볼 곳 {one['count']}개를 고치거나 괜찮다고 표시한 뒤에 확정할 수 있습니다")
        _set_info(path, confirmed=one["v"] if on else None)
    return {"confirmed": one["v"] if on else None}


def adoptable(key):
    """What 반영 puts in for a draft 확정 whose drawing the catalog now has: (the item, "top/top038"; its pieces and the
    designer's changes to them, under its name). ValueError when it is not so."""
    path = _dir(key)
    v = _info(path).get("confirmed")
    if not v:
        raise ValueError("확정한 시안만 반영할 수 있습니다")
    one = read(key, v)
    if one["adopted"]:
        raise ValueError("이미 반영했습니다")
    if not one["match"]:
        raise ValueError("지금 카탈로그에 이 시안과 같은 SVG가 없습니다")
    item = f"{one['slot']}/{one['match'][0]}"

    def named(k):
        return k.replace(one["id"], item, 1)
    return item, [{**i, "id": named(i["id"])} for i in one["items"]], {named(k): p for k, p in one["parts"].items()}


def adopted(key, item):
    with _lock:
        _set_info(_dir(key), adopted=item)


def trash(body):
    """POST /api/outfit-drafts/trash {"key"}: moved to outfit_drafts/.trash (nothing is deleted) -> saved()."""
    path = _dir(body.get("key") if isinstance(body, dict) else None)
    with _lock:
        if any(k == path.name for k, _ in _going):
            raise ValueError("점검이 끝난 뒤에 지울 수 있습니다")
        if not _info(path).get("adopted"):
            _open(path)
        to = folder() / ".trash" / f"{path.name}-{time.strftime('%Y%m%dT%H%M%S')}"
        to.parent.mkdir(exist_ok=True)
        os.replace(path, to)
    return saved()


def page(key, v):
    """The 리깅 테스트 page with the draft in it (GET rig_test/index.html?draft=<key>&v=<version>)."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import draft
    return draft.page_with({k: x for k, x in read(key, v).items() if k != "svg"})
