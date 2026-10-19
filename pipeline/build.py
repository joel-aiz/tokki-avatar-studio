"""Build rig + motion, export Lottie and animated SVG, and verify both.

usage: .venv/bin/python pipeline/build.py [--no-browser-verify]
(normally run through ./run.sh)

Deliverables (output/):
  avatar_<motion>.json        Lottie
  avatar_<motion>.svg         animated SVG (SMIL)
  <motion>_preview.html       SVG and Lottie side by side (lottie-web inlined, works offline)
  index.html                  every animated SVG in one grid, labelled with its emotion

Verification (build/):
  rig.json, rig_overlay.png, weights_overlay.png   auto-rig result
  frames/<motion>/            verification renders
  <motion>_compare.png        rows: SVG (Chrome) / Lottie (lottie-web) / Lottie (rlottie)
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from auto_rig import build_rig, describe
from export_lottie import export_lottie
from export_svg import export_svg
import motions

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"    # intermediate + verification
OUTPUT = ROOT / "output"  # deliverables
TOOLS = ROOT / "tools"
BAKE_STEP = 2

# motion name -> (kind, Korean label) shown on output/index.html
LABELS = {
    "idle": ("동작", "기본 대기"),
    "wave": ("동작", "손 흔들기"),
    "sway": ("동작", "살랑살랑"),
    "talk": ("동작", "말하기"),
    "smile": ("감정", "기쁨 · 웃음"),
    "hop": ("감정", "신남 · 깡충"),
    "angry": ("감정", "화남"),
    "cry": ("감정", "슬픔 · 울음"),
    "tired": ("감정", "피곤함"),
    "nervous": ("감정", "긴장 · 초조"),
    "scared": ("감정", "무서움 · 겁먹음"),
    "surprised": ("감정", "놀람"),
    "think": ("감정", "생각 중"),
    "wink": ("감정", "윙크"),
    "shy": ("감정", "부끄러움"),
    "love": ("감정", "사랑에 빠짐"),
    "bored": ("감정", "지루함"),
    "dizzy": ("감정", "어지러움"),
    "sulky": ("감정", "시무룩 · 짜증"),
    "tease": ("감정", "깐죽거림 · 비웃음"),
    "celebrate": ("감정", "축하 · 만세"),
    "touched": ("감정", "감동"),
    "doubt": ("감정", "의심"),
    "unamused": ("감정", "어이없음"),
    "disgust": ("감정", "역겨움 · 우웩"),
    "curious": ("감정", "궁금함"),
    "awkward": ("감정", "머쓱"),
    "relief": ("감정", "안도"),
    "realize": ("감정", "깨달음"),
    "nod": ("동작", "끄덕임 (긍정)"),
    "shake": ("동작", "도리도리 (부정)"),
    "expect": ("감정", "기대 · 두근"),
    "look_around": ("동작", "두리번거리기"),
    "sorry": ("감정", "미안"),
    "thanks": ("감정", "감사"),
    "listen": ("동작", "경청 (듣는 중)"),
    "ponder": ("동작", "생각 중 대기"),
}


def write_index(names):
    cards = []
    for name in names:
        kind, label = LABELS.get(name, ("동작", name))
        cards.append(f"""  <figure>
    <img src="avatar_{name}.svg" alt="{label} ({name})" loading="lazy">
    <figcaption>
      <span class="kind kind-{'emotion' if kind == '감정' else 'action'}">{kind}</span>
      <strong>{label}</strong> <code>{name}</code>
      <nav><a href="avatar_{name}.svg">SVG</a> · <a href="avatar_{name}.json">Lottie</a> · <a href="{name}_preview.html">비교</a></nav>
    </figcaption>
  </figure>""")
    html = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Avatar Motions</title>
<style>
  :root {{ --bg: #f4f4f2; --fg: #222; --muted: #777; --card: #fff; --line: #e3e3df;
          --emotion: #d9485f; --action: #3a6fd8; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg: #1d1d1f; --fg: #eee; --muted: #999; --card: #2a2a2d; --line: #3a3a3e;
            --emotion: #ff7a8c; --action: #7aa2ff; }}
  }}
  body {{ margin: 0; background: var(--bg); color: var(--fg); font: 14px system-ui, sans-serif; padding: 24px 16px; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; text-align: center; }}
  p.sub {{ margin: 0 0 20px; text-align: center; color: var(--muted); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 16px;
           max-width: 1280px; margin: 0 auto; }}
  figure {{ margin: 0; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 10px; }}
  img {{ width: 100%; height: auto; aspect-ratio: 545 / 763; display: block; }}
  figcaption {{ padding-top: 8px; text-align: center; line-height: 1.7; }}
  strong {{ font-size: 15px; }}
  code {{ color: var(--muted); font-size: 12px; }}
  .kind {{ display: inline-block; font-size: 11px; padding: 0 7px; border-radius: 99px; margin-right: 4px;
           border: 1px solid currentColor; vertical-align: 1px; }}
  .kind-emotion {{ color: var(--emotion); }}
  .kind-action {{ color: var(--action); }}
  nav {{ font-size: 12px; color: var(--muted); }}
  a {{ color: inherit; }}
</style></head>
<body>
<h1>Avatar Motions</h1>
<p class="sub">애니메이션 SVG {len(names)}종 · 카드 아래 링크로 원본 SVG, Lottie JSON, SVG/Lottie 비교 화면을 열 수 있습니다</p>
<div class="grid">
{chr(10).join(cards)}
</div>
</body></html>"""
    (OUTPUT / "index.html").write_text(html)


def write_preview(lottie, svg, name):
    local_js = TOOLS / "node_modules/lottie-web/build/player/lottie.min.js"
    if local_js.exists():  # inline: works offline
        lottie_js = f"<script>{local_js.read_text()}</script>"
    else:
        lottie_js = '<script src="https://cdnjs.cloudflare.com/ajax/libs/lottie-web/5.12.2/lottie.min.js"></script>'
    html = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>Avatar Motion Preview</title>
<style>
  :root {{ --bg: #f4f4f2; --fg: #222; --card: #fff; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg: #1d1d1f; --fg: #eee; --card: #2a2a2d; }} }}
  body {{ margin: 0; background: var(--bg); color: var(--fg); font: 14px system-ui, sans-serif; padding: 16px; }}
  .row {{ display: flex; flex-wrap: wrap; gap: 16px; justify-content: center; }}
  figure {{ margin: 0; background: var(--card); border-radius: 8px; padding: 8px; width: min(100%, 360px); }}
  figure > div, figure > svg {{ width: 100%; height: auto; aspect-ratio: {lottie["w"]} / {lottie["h"]}; display: block; }}
  figcaption {{ text-align: center; padding-top: 6px; }}
</style></head>
<body>
<div class="row">
  <figure>{svg}<figcaption>SVG (SMIL)</figcaption></figure>
  <figure><div id="lottie"></div><figcaption>Lottie (lottie-web)</figcaption></figure>
</div>
{lottie_js}
<script>
  lottie.loadAnimation({{ container: document.getElementById('lottie'), renderer: 'svg', loop: true,
                         autoplay: true, animationData: {json.dumps(lottie, separators=(",", ":"))} }});
</script>
</body></html>"""
    (OUTPUT / f"{name}_preview.html").write_text(html)


def load_rgba(path_or_img):
    img = path_or_img if isinstance(path_or_img, Image.Image) else Image.open(path_or_img)
    a = np.asarray(img.convert("RGBA"), np.float32) / 255
    return np.concatenate([a[..., :3] * a[..., 3:], a[..., 3:]], axis=2)  # premultiplied


def compare(a, b):
    diff = np.abs(a - b).max(axis=2)
    return float(np.sqrt(((a - b) ** 2).mean())), float((diff > 0.1).mean() * 100)


def verify(lottie_path, svg_path, motion, browser=True):
    """browser=False skips the Chrome renders (SVG, lottie-web) and checks rlottie only."""
    from rlottie_python import LottieAnimation

    check = motion.check_frames
    frames_dir = BUILD / "frames" / motion.name
    frames_arg = ",".join(map(str, check))
    if browser:
        for mode, src in (("svg", svg_path), ("lottie", lottie_path)):
            subprocess.run(["node", str(TOOLS / "render_frames.js"), mode, str(src), str(frames_dir),
                            frames_arg, str(motion.fps)], check=True)
    rl = LottieAnimation.from_file(str(lottie_path))

    target = load_rgba(ROOT / "avatar.png")
    renders = {}
    for f in check:
        renders[f] = {"rlottie": load_rgba(rl.render_pillow_frame(frame_num=f))}
        if browser:
            renders[f]["svg"] = load_rgba(frames_dir / f"svg_{f:03d}.png")
            renders[f]["lottie-web"] = load_rgba(frames_dir / f"lottie_{f:03d}.png")

    print("frame 0 vs avatar.png  (RMSE, % pixels off by >10%)")
    for name, img in renders[0].items():
        rmse, bad = compare(target, img)
        print(f"  {name:11s} {rmse:.4f}  {bad:.2f}%")
    if browser:
        print("renderer agreement per frame  svg~lottie-web | lottie-web~rlottie")
        for f in check:
            r = renders[f]
            a, b = compare(r["svg"], r["lottie-web"]), compare(r["lottie-web"], r["rlottie"])
            print(f"  frame {f:3d}: {a[0]:.4f} ({a[1]:.2f}%) | {b[0]:.4f} ({b[1]:.2f}%)")

    rows = ("svg", "lottie-web", "rlottie") if browser else ("rlottie",)
    W, H = target.shape[1] // 2, target.shape[0] // 2
    sheet = Image.new("RGB", (W * len(check), H * len(rows)), "white")
    draw = ImageDraw.Draw(sheet)
    for row, name in enumerate(rows):
        for col, f in enumerate(check):
            pm = renders[f][name]
            rgb = pm[..., :3] + (1 - pm[..., 3:])  # composite premultiplied onto white
            tile = Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)).resize((W, H))
            sheet.paste(tile, (col * W, row * H))
            draw.text((col * W + 6, row * H + 6), f"{name} f{f}", fill="black")
    sheet.save(BUILD / f"{motion.name}_compare.png")


def draw_rig(rig):
    """Bones as lines from pivot to child pivots, over the avatar."""
    img = Image.open(ROOT / "avatar.png").convert("RGBA")
    bg = Image.new("RGBA", img.size, "white")
    bg.alpha_composite(img)
    bg = Image.blend(bg, Image.new("RGBA", img.size, "white"), 0.45)
    d = ImageDraw.Draw(bg)
    for b in rig.bones.values():
        if b.parent:
            d.line([rig.bones[b.parent].pivot, b.pivot], fill=(40, 90, 220, 255), width=2)
    for b in rig.bones.values():
        x, y = b.pivot
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(220, 40, 60, 255))
        d.text((x + 6, y - 6), b.name, fill=(0, 0, 0, 255))
    for side, arm in rig.geometry["arms"].items():
        d.line([tuple(arm["elbow"]), tuple(arm["hand"])], fill=(40, 90, 220, 255), width=2)
    bg.save(BUILD / "rig_overlay.png")

    # region labels that drive the body/outfit weights, tinted over the avatar
    colors = np.array([[0, 0, 0], [120, 120, 120], [40, 110, 230], [230, 70, 60], [40, 170, 90], [230, 190, 40]],
                      np.float32)
    base = np.asarray(Image.open(ROOT / "avatar.png").convert("RGBA"), np.float32)
    rgb = base[..., :3] * (base[..., 3:] / 255) + 255 * (1 - base[..., 3:] / 255)
    tint = colors[rig.labels]
    mixed = np.where(base[..., 3:] > 0, 0.5 * rgb + 0.5 * tint, 0.8 * 255 + 0.2 * tint)
    Image.fromarray(mixed.astype(np.uint8)).save(BUILD / "weights_overlay.png")


def main():
    browser = "--no-browser-verify" not in sys.argv[1:]
    OUTPUT.mkdir(exist_ok=True)
    rig, canvas = build_rig(BUILD / "scene.json")
    (BUILD / "rig.json").write_text(json.dumps(describe(rig), indent=2))
    draw_rig(rig)
    names = []
    for make_motion in motions.ALL:
        motion = make_motion()
        build_motion(rig, canvas, motion, browser)
        names.append(motion.name)
    write_index(names)


def build_motion(rig, canvas, motion, browser=True):
    print(f"== {motion.name}")
    lottie = export_lottie(rig, motion, canvas, BAKE_STEP)
    lottie_path = OUTPUT / f"avatar_{motion.name}.json"
    lottie_path.write_text(json.dumps(lottie, separators=(",", ":")))

    svg = export_svg(rig, motion, canvas, BAKE_STEP)
    svg_path = OUTPUT / f"avatar_{motion.name}.svg"
    svg_path.write_text(svg)

    write_preview(lottie, svg, motion.name)
    for p in (lottie_path, svg_path):
        print(f"wrote {p.relative_to(ROOT)} ({p.stat().st_size / 1024:.1f} KB)")
    verify(lottie_path, svg_path, motion, browser)


if __name__ == "__main__":
    main()
