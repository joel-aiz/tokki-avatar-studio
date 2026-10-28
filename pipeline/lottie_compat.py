"""Will a Lottie play the same on iOS (lottie-ios 4) and Android (lottie-android 6) as in the studio (lottie-web)?

The studio's Lottie is built from a few kinds of things only: null layers (the bones) and shape layers of groups,
paths, fills and strokes, keyframed. Those the three players draw alike. problems() names whatever else is in a
Lottie, and the things the mobile players take otherwise:
  - lottie-ios's Core Animation engine (its default) gives up on some (a stroke under a group scaled unevenly,
    trims on fills, rounded corners, time remapping) and falls back to its slower Main Thread engine;
  - lottie-android leaves out effects, expressions and 3D, merges paths only when the app turns it on, and
    blends a few modes only;
  - an animated path whose keyframes differ in their points is drawn torn (the players interpolate point by point).
Checked against lottie-ios 4.6.1's sources (Private/CoreAnimation: compatibilityAssert, logCompatibilityIssue).
"""

LAYER_KINDS = {3: "뼈(null)", 4: "모양"}
SHAPE_KINDS = {"gr", "sh", "fl", "st", "tr"}
# layer keys the players take otherwise (key -> what goes wrong)
LAYER_UNSUPPORTED = {
    "masksProperties": "마스크(Core Animation 엔진·Android가 일부 모드만 지원)",
    "tt": "트랙 매트", "td": "트랙 매트",
    "ef": "레이어 효과(iOS·Android 모두 무시)",
    "tm": "시간 재매핑(Core Animation 엔진이 거부, Android는 프리컴프에서만)",
}
SHAPE_UNSUPPORTED = {
    "mm": "경로 병합(Android는 앱이 켜야 그림, Core Animation 엔진이 거부)",
    "tm": "경로 자르기(채움과 함께면 Core Animation 엔진이 거부)",
    "rd": "둥근 모서리(Core Animation 엔진이 거부)",
    "rp": "반복", "gf": "그라데이션 채움", "gs": "그라데이션 선",
    "rc": "사각형", "el": "원", "sr": "별", "pb": "퍼커",
}
MAX_PROBLEMS = 20


def problems(lottie):
    """What in the Lottie would play otherwise on iOS or Android (in Korean, at most MAX_PROBLEMS); [] if nothing."""
    out = []

    def say(text):
        if text not in out:
            out.append(text)

    if not isinstance(lottie, dict):
        return ["Lottie가 아닙니다"]
    if not isinstance(lottie.get("v"), str):
        say("버전(v)이 없습니다: lottie-ios가 읽지 못합니다")
    for key in ("fr", "ip", "op", "w", "h"):
        if not isinstance(lottie.get(key), (int, float)) or isinstance(lottie.get(key), bool):
            say(f"{key}가 숫자가 아닙니다: lottie-ios가 읽지 못합니다")
    if lottie.get("ddd") == 1:
        say("3D 애니메이션: Android가 지원하지 않습니다")
    if lottie.get("assets"):
        say("에셋(이미지·프리컴프): 파일 하나로 재생되지 않을 수 있습니다")
    layers = lottie.get("layers")
    if not isinstance(layers, list) or not layers:
        return out + ["레이어가 없습니다"]

    inds = [layer.get("ind") for layer in layers if isinstance(layer, dict)]
    if len(set(inds)) != len(inds):
        say("레이어 번호(ind)가 겹칩니다: 부모 연결이 플레이어마다 달라집니다")
    parents = {layer.get("ind"): layer.get("parent") for layer in layers if isinstance(layer, dict)}
    for layer in layers:
        name = f"레이어 '{layer.get('nm', layer.get('ind'))}'"
        if layer.get("ty") not in LAYER_KINDS:
            say(f"{name}: 지원을 확인하지 않은 레이어 종류(ty {layer.get('ty')})")
            continue
        for key in ("ind", "ip", "op", "st", "ks"):
            if key not in layer:
                say(f"{name}: {key}가 없습니다(lottie-ios는 필수)")
        if layer.get("ddd") == 1:
            say(f"{name}: 3D 레이어(Android가 지원하지 않음)")
        if layer.get("bm", 0) != 0:
            say(f"{name}: 혼합 모드(Android가 일부만 지원)")
        for key, what in LAYER_UNSUPPORTED.items():
            if layer.get(key):
                say(f"{name}: {what}")
        if "parent" in layer:
            seen, at = set(), layer.get("ind")
            while at in parents and parents[at] is not None:
                if parents[at] not in parents:
                    say(f"{name}: 부모 레이어 {parents[at]}가 없습니다")
                    break
                if at in seen:
                    say(f"{name}: 부모가 돌고 돕니다")
                    break
                seen.add(at)
                at = parents[at]
        _properties(layer.get("ks"), name, say)
        _shapes(layer.get("shapes") or [], name, False, say)
    return out[:MAX_PROBLEMS]


def _shapes(items, name, uneven, say):
    """Shape items in order: a group's transform applies to what is drawn beside it in the group."""
    tr = next((i for i in items if isinstance(i, dict) and i.get("ty") == "tr"), None)
    if tr:
        scale = tr.get("s") or {}
        keys = [k.get("s") for k in scale.get("k", [])] if scale.get("a") == 1 else [scale.get("k")]
        uneven = uneven or any(isinstance(s, list) and len(s) >= 2 and s[0] != s[1] for s in keys)
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = item.get("ty")
        if kind in SHAPE_UNSUPPORTED:
            say(f"{name}: {SHAPE_UNSUPPORTED[kind]}")
            continue
        if kind not in SHAPE_KINDS:
            say(f"{name}: 지원을 확인하지 않은 모양(ty {kind})")
            continue
        _properties(item, name, say)
        if kind == "gr":
            _shapes(item.get("it") or [], name, uneven, say)
        elif kind == "sh":
            _path(item.get("ks") or {}, name, say)
        elif kind in ("fl", "st"):
            _color(item.get("c") or {}, name, say)
            if kind == "st":
                if "lc" not in item or "lj" not in item:
                    say(f"{name}: 선의 끝·이음 모양(lc·lj)이 없습니다(예전 Android에서 오류)")
                if item.get("d"):
                    say(f"{name}: 점선(Core Animation 엔진은 움직이는 점선을 거부)")
                if uneven:
                    say(f"{name}: x·y 배율이 다른 그룹 안의 선(Core Animation 엔진이 거부)")


def _properties(obj, name, say):
    """A transform's or shape item's properties: expressions (lottie-ios and lottie-android run none) and keyframes
    out of order."""
    if not isinstance(obj, dict):
        return
    for key, prop in obj.items():
        if not isinstance(prop, dict) or "k" not in prop:
            continue
        if isinstance(prop.get("x"), str):
            say(f"{name}: 표현식(iOS·Android 모두 실행하지 않음)")
        if prop.get("a") == 1:
            times = [k.get("t") for k in prop["k"] if isinstance(k, dict)]
            if not times or any(not isinstance(t, (int, float)) for t in times) or times != sorted(times):
                say(f"{name}: 키프레임 시간이 순서대로가 아닙니다")


def _path(ks, name, say):
    if isinstance(ks.get("x"), str):
        say(f"{name}: 표현식(iOS·Android 모두 실행하지 않음)")
    shapes = [k["s"][0] if isinstance(k.get("s"), list) else k.get("s")
              for k in ks.get("k", []) if isinstance(k, dict) and "s" in k] if ks.get("a") == 1 else [ks.get("k")]
    if any(not isinstance(s, dict) or not (len(s.get("v", [])) == len(s.get("i", [])) == len(s.get("o", [])))
           for s in shapes):
        say(f"{name}: 경로의 점(v)과 손잡이(i·o) 수가 다릅니다")
        return
    if len({(len(s["v"]), bool(s.get("c"))) for s in shapes}) > 1:
        say(f"{name}: 움직이는 경로의 점 수나 닫힘이 키프레임마다 다릅니다(모바일에서 찢어져 그려짐)")


def _color(c, name, say):
    values = [k.get("s") for k in c.get("k", []) if isinstance(k, dict)] if c.get("a") == 1 else [c.get("k")]
    for v in values:
        if v is None:
            continue
        if not isinstance(v, list) or len(v) not in (3, 4) or any(not 0 <= x <= 1 for x in v):
            say(f"{name}: 색이 0~1 범위의 RGB(A)가 아닙니다")
            return
