// ---- 조각 (parts_edit.js, put into the page by build.py): a converted v2 outfit's pieces apart by bone, a piece picked
// and its points and handles moved, an SVG drawn by the designer put in its place, its color changed; seen at once in
// the pose or the motion on the left, saved to tools/pose_rig_lab/part_overrides.json (PUT /api/rig-test/parts: the
// studio alone; opened from a file or in the app the changes stay on the page). The pieces are in the page's units
// (the 200 × 280 drawing), at the studio's rest; a piece exported as SVG is on that whole drawing, the item's other
// pieces faint behind it (group "ref"), so the designer's file comes back on the same place.
(() => {
  const OWN = DRAFT?.catalog ? null : DRAFT;  // (a 시안's pieces are kept with it; a catalog's outfit's as ever)
  const EDIT_ITEMS = (PARTS_V2 || []).filter((it) => !it.id.includes("#") && (!DRAFT || it.id.split("/")[1] === DRAFT.id.split("/")[1])).map((it) => it.id);  // (the page of one outfit edits it alone)
  if (!EDIT_ITEMS.length) return;
  const BONE_ORDER = ["torso", "upperL", "foreL", "upperR", "foreR", "pelvis", "thighL", "calfL", "thighR", "calfR", "head"];
  // which way a bone's pieces go when apart (분리해서 보기), page units per step
  const APART = { torso: [0, -1], head: [0, -2], upperL: [-1.2, -0.4], foreL: [-1.8, 0.4], upperR: [1.2, -0.4], foreR: [1.8, 0.4],
                  pelvis: [0, 0.4], thighL: [-0.8, 1], calfL: [-1.2, 1.8], thighR: [0.8, 1], calfR: [1.2, 1.8] };
  const NUM = /-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/gi;
  const r3 = (v) => +(+v).toFixed(3);

  // ---- paths: any SVG path data as absolute M / L / C / Z segments (H, V, S, Q, T made L and C; an arc A made a line
  // to its end, said as a warning), and written back
  function parsePath(d, warn) {
    const out = [], toks = [];
    d.replace(/([MmLlHhVvCcSsQqTtAaZz])|(-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)/gi, (m, c, n) => { toks.push(c || +n); return m; });
    let i = 0, cmd = null, x = 0, y = 0, sx = 0, sy = 0, lc = null, lq = null;
    const num = () => toks[i++];
    while (i < toks.length) {
      if (typeof toks[i] === "string") cmd = toks[i++];
      else if (cmd === null) break;
      const rel = cmd === cmd.toLowerCase() && cmd !== "z" && cmd !== "Z", C = cmd.toUpperCase();
      const P = () => { const a = num(), b = num(); return rel ? [x + a, y + b] : [a, b]; };
      if (C === "Z") { out.push({ c: "Z" }); x = sx; y = sy; lc = lq = null; continue; }
      if (C === "M") { const p = P(); out.push({ c: "M", p }); [x, y] = p; [sx, sy] = p; cmd = rel ? "l" : "L"; lc = lq = null; continue; }
      if (C === "L") { const p = P(); out.push({ c: "L", p }); [x, y] = p; lc = lq = null; continue; }
      if (C === "H") { const a = num(); x = rel ? x + a : a; out.push({ c: "L", p: [x, y] }); lc = lq = null; continue; }
      if (C === "V") { const a = num(); y = rel ? y + a : a; out.push({ c: "L", p: [x, y] }); lc = lq = null; continue; }
      if (C === "C") { const a = P(), b = P(), p = P(); out.push({ c: "C", a, b, p }); lc = b; [x, y] = p; lq = null; continue; }
      if (C === "S") { const a = lc ? [2 * x - lc[0], 2 * y - lc[1]] : [x, y], b = P(), p = P();
        out.push({ c: "C", a, b, p }); lc = b; [x, y] = p; lq = null; continue; }
      if (C === "Q" || C === "T") {
        const q = C === "Q" ? P() : lq ? [2 * x - lq[0], 2 * y - lq[1]] : [x, y], p = P();
        out.push({ c: "C", a: [x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)], b: [p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1])], p });
        lq = q; [x, y] = p; lc = null; continue;
      }
      if (C === "A") { num(); num(); num(); num(); num(); const p = P(); out.push({ c: "L", p }); [x, y] = p; lc = lq = null;
        if (warn) warn("호(A)는 직선으로 바꿨습니다"); continue; }
      break;  // (an unknown letter: the rest left out)
    }
    return out;
  }
  const writePath = (segs) => segs.map((s) => s.c === "Z" ? "Z" : s.c === "C" ? `C${[...s.a, ...s.b, ...s.p].map(r3).join(" ")}`
    : `${s.c}${s.p.map(r3).join(" ")}`).join("");
  const mapSegs = (segs, f) => segs.map((s) => s.c === "Z" ? s : s.c === "C" ? { c: "C", a: f(s.a), b: f(s.b), p: f(s.p) } : { c: s.c, p: f(s.p) });
  const bboxOf = (segs) => { const xs = [], ys = [];
    for (const s of segs) for (const k of ["a", "b", "p"]) if (s[k]) { xs.push(s[k][0]); ys.push(s[k][1]); }
    return xs.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] : [0, 0, 1, 1]; };

  // ---- an SVG file as paths on the page's drawing: its viewBox (or width/height) is the 200 × 280 drawing; transforms
  // taken in; rect, circle, ellipse, polygon made paths; shapes with no fill (lines) left out, said
  function svgPaths(text, warns) {
    const doc = new DOMParser().parseFromString(text, "image/svg+xml"), root = doc.documentElement;
    if (root.nodeName !== "svg" || doc.querySelector("parsererror")) throw new Error("SVG 파일이 아닙니다");
    const vb = (root.getAttribute("viewBox") || "").match(NUM)?.map(Number)
      || [0, 0, parseFloat(root.getAttribute("width")) || 200, parseFloat(root.getAttribute("height")) || 280];
    if (Math.abs(vb[2] / vb[3] - 200 / 280) > 0.02) warns.push(`캔버스 비율이 200×280과 다릅니다(${vb[2]}×${vb[3]}). 내보낸 파일의 프레임 그대로 고쳐 주세요`);
    const k = 200 / vb[2], top = [k, 0, 0, k, -vb[0] * k, -vb[1] * k];
    const tf = (s) => { let m = [1, 0, 0, 1, 0, 0];
      for (const [, f, a] of (s || "").matchAll(/(matrix|translate|scale|rotate)\s*\(([^)]*)\)/g)) {
        const v = (a.match(NUM) || []).map(Number);
        const n = f === "matrix" ? v : f === "translate" ? [1, 0, 0, 1, v[0] || 0, v[1] || 0]
          : f === "scale" ? [v[0], 0, 0, v[1] ?? v[0], 0, 0] : (() => { const r = v[0] * Math.PI / 180, c = Math.cos(r), sn = Math.sin(r);
            const R = [c, sn, -sn, c, 0, 0]; return v.length > 2 ? mul(tr(v[1], v[2]), mul(R, tr(-v[1], -v[2]))) : R; })();
        m = mul(m, n);
      }
      return m; };
    const styleOf = (el, key) => { for (let e = el; e && e.getAttribute; e = e.parentNode) {
        const st = (e.getAttribute("style") || "").match(new RegExp(`(?:^|;)\\s*${key}\\s*:\\s*([^;]+)`));
        if (st) return st[1].trim(); if (e.getAttribute(key)) return e.getAttribute(key); }
      return null; };
    const ref = doc.getElementById("ref"), only = doc.getElementById("piece");
    const out = [];
    for (const el of (only || root).querySelectorAll("path, rect, circle, ellipse, polygon")) {
      if (ref && ref.contains(el)) continue;
      if (el.closest("defs, clipPath, mask")) continue;
      const fill = styleOf(el, "fill");
      if (fill === "none" || styleOf(el, "display") === "none") { warns.push("채움 없는 선은 뺐습니다(조각은 면으로 그립니다)"); continue; }
      const n = (a) => parseFloat(el.getAttribute(a)) || 0, t = el.tagName;
      let d = t === "path" ? el.getAttribute("d") || ""
        : t === "rect" ? `M${n("x")} ${n("y")}H${n("x") + n("width")}V${n("y") + n("height")}H${n("x")}Z`
        : t === "polygon" ? "M" + (el.getAttribute("points") || "").trim().replace(/\s+/g, " ").replace(/^(\S+[ ,]\S+)/, "$1L") + "Z"
        : (() => { const cx = n("cx"), cy = n("cy"), rx = t === "circle" ? n("r") : n("rx"), ry = t === "circle" ? n("r") : n("ry"), q = 0.5522847;
            return `M${cx + rx} ${cy}C${cx + rx} ${cy + ry * q} ${cx + rx * q} ${cy + ry} ${cx} ${cy + ry}C${cx - rx * q} ${cy + ry} ${cx - rx} ${cy + ry * q} ${cx - rx} ${cy}` +
              `C${cx - rx} ${cy - ry * q} ${cx - rx * q} ${cy - ry} ${cx} ${cy - ry}C${cx + rx * q} ${cy - ry} ${cx + rx} ${cy - ry * q} ${cx + rx} ${cy}Z`; })();
      let m = top;
      const chain = []; for (let e = el; e && e !== root.parentNode && e.getAttribute; e = e.parentNode) chain.unshift(e);
      for (const e of chain) m = mul(m, tf(e.getAttribute("transform")));
      const segs = mapSegs(parsePath(d, (w) => warns.push(w)), (p) => apply(m, p));
      if (!segs.length) continue;
      const q = { d: writePath(segs) };
      if (fill && /^#[0-9a-f]{3,8}$/i.test(fill)) q.fill = fill.toUpperCase();
      const op = styleOf(el, "fill-opacity") ?? styleOf(el, "opacity");
      if (op !== null && +op < 1) q["fill-opacity"] = String(r3(op));
      out.push(q);
    }
    if (!out.length) throw new Error("면으로 그린 모양이 없습니다");
    return out;
  }

  // ---- state
  let report = null, checking = false;  // the report card of the piece picked (Claude 검사), and a check going
  // a bottom's pieces (and the skin legs') are each hip width's own: the ones edited are of the width worn
  const keyOf = (id) => { const k = id + (id.startsWith("bottom/") ? hipSfx(id) : id === "base/legs" ? hipSfx($("outfitV2Bottom").value) : ""); return PIECES_AS_CONVERTED[k] ? k : id; };
  const plain = (id) => id.replace(/#.*/, "");
  let item = keyOf(EDIT_ITEMS[0]), picked = null, apart = 3, edits = {}, drag = null, selPt = null, saving = false, canSave = false, canCheck = false;  // (canCheck: not in the app, which has no Node or Chrome)
  const undo = [];
  const converted = (id) => PIECES_AS_CONVERTED[id] || [];
  // the piece as now on the page: the overrides saved or being edited, else as converted
  const current = (id, i) => edits[id] && i in edits[id] ? edits[id][i] : partOverrides[id]?.[i] ?? null;
  const pathsOf = (id, i) => current(id, i)?.paths ?? [{ d: converted(id)[i].d, fill: converted(id)[i].fill,
    ...(converted(id)[i]["data-color"] ? { "data-color": converted(id)[i]["data-color"] } : {}) }];
  const stale = (id, i) => { const o = partOverrides[id]?.[i]; return !!o && o.from !== pieceHash(converted(id)[i].d); };
  const changed = () => Object.keys(edits[item] || {}).length > 0;

  // ---- the card
  const card = document.createElement("div");
  card.className = "card"; card.id = "partsCard"; card.style.flexBasis = "100%";
  // the item's pieces apart (left, as large as the pane lets: its own box, not the 200 × 280 drawing), named by what
  // each is under its bone; the piece picked (right) zoomed with its points, its tools in groups under it
  card.innerHTML = `<style>
      #partsCard .pe-head { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
      #partsCard .pe-slot { display: inline-flex; gap: 6px; align-items: center; }
      #partsCard .pe-slot button { margin: 0; }
      #partsCard .pe-body { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(320px, 1fr); gap: 16px; margin-top: 10px; align-items: start; }
      #partsCard #peAll { display: block; width: 100%; height: auto; max-height: calc(100vh - 300px); background: #fafaf8; border-radius: 8px; cursor: pointer; }
      #partsCard #peEdit { display: block; width: 100%; aspect-ratio: 1; max-height: calc(100vh - 360px); background: #fff; border: 1px solid var(--line); border-radius: 8px; touch-action: none; }
      #partsCard .pe-bone { margin-top: 8px; font-size: 12px; }
      #partsCard .pe-bone > b { display: block; color: var(--muted); font-weight: 600; margin-bottom: 4px; }
      #partsCard .pe-pieces { display: flex; flex-wrap: wrap; gap: 4px; }
      #partsCard .pe-pieces button { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; padding: 3px 8px; margin: 0; }
      #partsCard .pe-pieces i { width: 10px; height: 10px; border-radius: 3px; border: 1px solid rgba(0,0,0,.2); display: inline-block; }
      #partsCard .pe-group { border-top: 1px solid #ececea; padding: 8px 0; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
      #partsCard .pe-group > span:first-child { width: 64px; color: var(--muted); font-size: 12px; font-weight: 600; }
      #partsCard .pe-group button { margin: 0; }
      #partsCard .pe-about { font-size: 12px; line-height: 1.55; color: var(--muted); background: var(--chip); border-radius: 8px; padding: 8px 10px; margin-bottom: 8px; }
      #partsCard .pe-about p { margin: 0 0 4px; }
      #partsCard .pe-about b { color: #333; }
      #partsCard .pe-about .pe-moves { color: #777; }
    </style>
    <div class="pe-head"><b>조각 수정</b> <span class="pe-slot"><button type="button" data-slot="peTop" aria-pressed="true" title="상의의 조각을 고칩니다">상의</button><select id="peTop" aria-label="고칠 상의"></select></span>
      <span class="pe-slot"><button type="button" data-slot="peBottom" aria-pressed="false" title="하의의 조각을 고칩니다">하의</button><select id="peBottom" aria-label="고칠 하의"></select></span>
      <label class="c" style="display:inline" title="조각을 뼈마다 떨어뜨려 보는 거리">조각 사이 간격 <input id="peApart" type="range" min="0" max="8" step="0.5" value="3" style="width:90px"></label>
      <span id="peSaved" style="color: var(--muted);font-size:12px"></span></div>
    <div class="pe-body">
      <div><svg id="peAll" class="view" viewBox="0 0 200 280"></svg>
        <div id="peList"></div></div>
      <div>
        <div id="peTitle" style="font-weight:600;margin-bottom:4px">왼쪽에서 고칠 조각을 누르세요</div>
        <div id="peAbout" class="pe-about" hidden></div>
        <svg id="peEdit"></svg>
        <p class="note" style="margin:4px 0">점(■)과 곡선 핸들(●)을 끌어 고칩니다. 점을 누른 뒤 Delete로 지우고, ⌘Z로 되돌립니다. 바뀐 모양은 프리뷰의 포즈·모션에 바로 보입니다.</p>
        <div id="peTools"></div>
        <div id="peWarn" class="warn" style="font-weight:400;font-size:12px"></div>
        <div id="peReport" style="margin-top:8px"></div>
        <div id="peWhole"></div>
        <div id="peFlow" style="margin-top:8px"></div>
      </div></div>`;
  $("paneParts").appendChild(card);
  // (the pane hidden, the pieces have no box to fit: fitted again once it shows)
  document.querySelector('#labNav button[data-pane="parts"]')?.addEventListener("click", () => requestAnimationFrame(fitAll));
  for (const [s, label, at, body] of [["peTop", "상의", "top/", "base/body"], ["peBottom", "하의", "bottom/", "base/legs"]]) $(s).innerHTML = [[label, at], ["몸", body]].map(([group, from]) => `<optgroup label="${group}">` +
    EDIT_ITEMS.filter((id) => id.startsWith(from)).map((id) => `<option value="${id}">${id.replace(/^(top|bottom)\//, "")}</option>`).join("") + "</optgroup>").join("");
  if (EDIT_ITEMS.length === 1) card.querySelectorAll(".pe-slot").forEach((s) => { s.style.display = "none"; });

  // the item shown on the left with the one edited (a top in 상의, a bottom in 하의)
  function wear(id) {
    id = plain(id);
    const it = PARTS_V2.find((x) => x.id === id);
    if (!it || id.startsWith("base/")) return;
    const sel = it.kind ? $("outfitV2Bottom") : $("outfitV2");
    if (sel && sel.value !== id) { sel.value = id; sel.dispatchEvent(new Event("input")); }
  }
  // the item's pieces apart by bone (the page's units), the one picked strong
  function drawAll() {
    const segsBy = converted(item).map((p, i) => ({ i, bone: p.bone, paths: pathsOf(item, i) }));
    $("peAll").innerHTML = segsBy.map(({ i, bone, paths }) => {
      const [dx, dy] = (APART[bone] || [0, 0]).map((v) => v * apart);
      const on = picked === i, faint = picked !== null && !on;
      return `<g data-i="${i}" transform="translate(${dx} ${dy})" opacity="${faint ? 0.35 : 1}">${paths.map((q) =>
        `<path d="${q.d}" fill="${q.fill || "#999"}"${q["fill-opacity"] ? ` fill-opacity="${q["fill-opacity"]}"` : ""}${on ? ' stroke="#E0483E" stroke-width="0.6"' : ""}/>`).join("")}</g>`;
    }).join("");
    $("peAll").querySelectorAll("g[data-i]").forEach((g) => g.onclick = () => pick(+g.dataset.i));
    fitAll();
    const byBone = {};
    converted(item).forEach((p, i) => (byBone[p.bone] = byBone[p.bone] || []).push(i));
    const state = (i) => (edits[item]?.[i] ? ["저장 안 함", " *"] : partOverrides[item]?.[i]
      ? (stale(item, i) ? ["저장한 뒤 자동 변환이 바뀜(고친 조각을 그대로 씁니다)", " ⚠"] : ["고쳐서 저장함", " ✎"]) : ["자동 변환 그대로", ""]);
    $("peList").innerHTML = BONE_ORDER.filter((b) => byBone[b]).map((b) => `<div class="pe-bone"><b>${LABEL[b] || b}</b><div class="pe-pieces">` +
      byBone[b].map((i) => { const [what, mark] = state(i), fill = pathsOf(item, i)[0]?.fill || "#999";
        return `<button data-i="${i}" aria-pressed="${picked === i}" title="${pieceName(item, i)} · ${what}"><i style="background:${fill}"></i>${
          pieceName(item, i)}${mark}</button>`; }).join("") + "</div></div>").join("") +
      `<p class="note" style="margin:8px 0 0">✎ 고쳐서 저장함 · * 저장 안 함 · ⚠ 저장한 뒤 자동 변환이 바뀜</p>`;
    $("peList").querySelectorAll("button").forEach((b) => b.onclick = () => pick(+b.dataset.i));
  }
  // what a piece is, as the designer would call it, numbered within its bone: 바탕 (the sleeve's base), 어깨 (the
  // torso's shoulder gone with the arm, parts_v2.py "part": "shoulder"), 관절 원 (a pattern's round past the elbow), 앞 팔 윤곽선, 그림자 (a dark see-through face),
  // 옷 색 면 (a face the catalog recolors), 무늬 (the rest: stripes, prints)
  function kindOf(p) {
    if (p.base) return "바탕";
    if (p.part === "shoulder") return "어깨";
    if (p.capPast) return "관절 원";
    if (p.frontLine) return "앞 팔 윤곽선";
    if (p["fill-opacity"]) return "그림자";
    if (p["data-color"]) return "옷 색 면";
    return "무늬";
  }
  function pieceName(id, i) {
    const all = converted(id), p = all[i], k = kindOf(p);
    const same = all.map((q, j) => [q, j]).filter(([q]) => q.bone === p.bone && kindOf(q) === k);
    return same.length > 1 ? `${k} ${same.findIndex(([, j]) => j === i) + 1}` : k;
  }
  // ---- what the piece picked does: its kind's role, the joints that move it, and the page's motions and poses that
  // move its bone (read off them: the bone's place from the body, the whole body's move and turn left out)
  const KIND_ABOUT = {
    "바탕": "소매의 바탕 면입니다. 무늬·그림자는 이 위에 그려지고, 이 면의 외곽이 소매의 모양이 됩니다. 옷 색을 바꾸면 이 면의 색이 바뀝니다.",
    "어깨": "몸통 그림의 어깨 부분을 떼어 팔에 붙인 면입니다(래글런 소매처럼). 팔을 돌릴 때 어깨가 몸통에 남아 팔 위로 튀어나오지 않고 팔과 함께 돕니다.",
    "관절 원": "팔꿈치에서 반대쪽 조각 위로 넘어가는 둥근 끝입니다. 팔꿈치를 굽혔을 때 위팔과 아래팔 사이가 벌어지거나 무늬가 끊겨 보이지 않게 메웁니다. 팔을 펴고 있으면 거의 가려집니다.",
    "앞 팔 윤곽선": "팔을 몸 앞으로 접을 때만 보이는 검정 15% 테두리입니다. 앞으로 온 아래팔과 몸통 사이를 갈라 줍니다. 쉬는 자세에서는 보이지 않습니다.",
    "그림자": "검정 반투명 면입니다. 주름·접힌 곳의 어두운 부분으로, 아래 면의 색을 그대로 비춰 보입니다.",
    "옷 색 면": "카탈로그가 옷 색을 바꿀 때 함께 칠해지는 면입니다. 고친 뒤에도 색 바꾸기를 따릅니다(같은 색으로 그린 면만).",
    "무늬": "줄무늬·프린트처럼 바탕 위에 얹힌 면입니다. 뼈를 따라 함께 움직이므로, 관절 근처의 무늬는 굽힐 때 끊기거나 겹쳐 보이는지 봅니다.",
  };
  const BONE_ABOUT = {
    torso: "몸통을 따라 움직입니다. 몸을 기울이거나 숙일 때 함께 돌고, 팔·다리 관절의 영향은 받지 않습니다.",
    upperL: "왼쪽 위팔을 따라 움직입니다. 어깨에서 팔을 들거나 내릴 때 돕니다.",
    upperR: "오른쪽 위팔을 따라 움직입니다. 어깨에서 팔을 들거나 내릴 때 돕니다.",
    foreL: "왼쪽 아래팔을 따라 움직입니다. 어깨와 팔꿈치를 함께 따르므로 팔을 들 때도, 팔꿈치를 굽힐 때도 움직입니다.",
    foreR: "오른쪽 아래팔을 따라 움직입니다. 어깨와 팔꿈치를 함께 따르므로 팔을 들 때도, 팔꿈치를 굽힐 때도 움직입니다.",
    pelvis: "골반을 따라 움직입니다. 몸 전체가 움직일 때만 함께 움직이고, 다리 관절의 영향은 받지 않습니다.",
    thighL: "왼쪽 허벅지를 따라 움직입니다. 엉덩이에서 다리를 벌리거나 모을 때 돕니다.",
    thighR: "오른쪽 허벅지를 따라 움직입니다. 엉덩이에서 다리를 벌리거나 모을 때 돕니다.",
    calfL: "왼쪽 종아리를 따라 움직입니다. 엉덩이와 무릎을 함께 따르므로 다리를 벌릴 때도, 무릎을 굽힐 때도 움직입니다.",
    calfR: "오른쪽 종아리를 따라 움직입니다. 엉덩이와 무릎을 함께 따르므로 다리를 벌릴 때도, 무릎을 굽힐 때도 움직입니다.",
    head: "머리를 따라 움직입니다. 고개를 끄덕이거나 갸웃할 때 돕니다.",
  };
  const MOVE_DEG = 3, MOVE_UNITS = 1.5;  // the bone turned this far, or its joint moved this far (lab units), from the rest
  let movesOf = null;
  function bonesMoved(st, R) {
    const s = { ...st, root: { ...st.root, angle: 0, move: [0, 0] } }, W = worlds(ruled(s), true), out = new Set();
    for (const b of Object.keys(R)) {
      if (!W[b] || !RIG.pivots[b]) continue;
      const turn = Math.abs(normAng(Math.atan2(W[b][1], W[b][0]) * 180 / Math.PI - Math.atan2(R[b][1], R[b][0]) * 180 / Math.PI));
      const [x0, y0] = apply(R[b], RIG.pivots[b]), [x1, y1] = apply(W[b], RIG.pivots[b]);
      if (turn > MOVE_DEG || Math.hypot(x1 - x0, y1 - y0) > MOVE_UNITS) out.add(b);
    }
    return out;
  }
  function boneMoves() {
    if (movesOf) return movesOf;
    movesOf = {};
    const R = worlds(down, true), add = (b, kind, name) => ((movesOf[b] = movesOf[b] || { motion: [], pose: [] })[kind].push(name));
    for (const [k, m] of Object.entries(MOTIONS)) {
      const seen = new Set(), end = motionEnd(m);
      for (let f = 0; f <= end; f += 3) for (const b of bonesMoved(motionAt(m, f), R)) seen.add(b);
      for (const b of seen) add(b, "motion", m.label || k);
    }
    for (const n of POSE_NAMES) for (const b of bonesMoved(POSES[n], R)) add(b, "pose", n);
    return movesOf;
  }
  function drawAbout() {
    const box = $("peAbout");
    if (picked === null) { box.hidden = true; box.innerHTML = ""; return; }
    const p = converted(item)[picked], k = kindOf(p);
    let mv = { motion: [], pose: [] };
    try { mv = boneMoves()[p.bone] || mv; } catch { mv = null; }
    // (a long list: its count and the first few, the whole on hover)
    const list = (xs) => `<span title="${esc(xs.join(", "))}">${xs.length}개 · ${esc(xs.length > 8 ? xs.slice(0, 8).join(", ") + " …" : xs.join(", "))}</span>`;
    const moves = !mv ? "" : mv.motion.length || mv.pose.length
      ? `<p class="pe-moves"><b>움직이는 모션</b> ${mv.motion.length ? list(mv.motion) : "없음"}</p>` +
        (mv.pose.length ? `<p class="pe-moves"><b>움직이는 포즈</b> ${list(mv.pose)}</p>` : "") +
        `<p class="pe-moves">고친 뒤 위 모션·포즈를 프리뷰에서 재생해 봅니다(목록에 마우스를 올리면 전체가 보입니다).</p>`
      : `<p class="pe-moves"><b>움직이는 모션</b> 이 페이지의 모션·포즈 중에는 이 뼈를 움직이는 것이 없습니다(몸 전체 이동만 따릅니다).</p>`;
    box.innerHTML = `<p><b>${esc(k)}</b> · ${esc(KIND_ABOUT[k] || "")}</p><p><b>${esc(LABEL[p.bone] || p.bone)}</b> · ${esc(BONE_ABOUT[p.bone] || "")}</p>${moves}`;
    box.hidden = false;
  }
  // the pieces' own box (apart as they are drawn), a little room round: the outfit fills the view
  function fitAll() {
    const svg = $("peAll");
    let b;
    try { b = svg.getBBox(); } catch { b = null; }
    if (!b || !b.width || !b.height) { svg.setAttribute("viewBox", "0 0 200 280"); return; }
    const pad = Math.max(b.width, b.height) * 0.04;
    svg.setAttribute("viewBox", [b.x - pad, b.y - pad, b.width + 2 * pad, b.height + 2 * pad].map((v) => +v.toFixed(2)).join(" "));
  }
  function pick(i) { picked = i; selPt = null; report = null; drawAll(); drawEdit(); drawAbout(); drawTools(); drawReport(); }

  // ---- the editor: the piece picked, zoomed, its points and handles to drag
  let view = [0, 0, 1, 1];
  function drawEdit() {
    const svg = $("peEdit");
    if (picked === null) { svg.innerHTML = ""; $("peTitle").textContent = "왼쪽에서 고칠 조각을 누르세요"; return; }
    const p = converted(item)[picked], paths = pathsOf(item, picked);
    $("peTitle").textContent = `${item} · ${LABEL[p.bone] || p.bone} · ${pieceName(item, picked)}${stale(item, picked) ? " (저장한 뒤 자동 변환이 바뀜)" : ""}`;
    const segsList = paths.map((q) => parsePath(q.d));
    if (!drag) {  // (the view kept while dragging)
      const bb = bboxOf(segsList.flat()), pad = Math.max(bb[2] - bb[0], bb[3] - bb[1]) * 0.12 + 1;
      const size = Math.max(bb[2] - bb[0], bb[3] - bb[1]) + 2 * pad;
      view = [(bb[0] + bb[2]) / 2 - size / 2, (bb[1] + bb[3]) / 2 - size / 2, size, size];
    }
    svg.setAttribute("viewBox", view.join(" "));
    const u = view[2] / 440;  // a screen px in the piece's units
    const others = converted(item).map((_, i) => i).filter((i) => i !== picked).map((i) => pathsOf(item, i).map((q) =>
      `<path d="${q.d}" fill="${q.fill || "#999"}" opacity="0.18"/>`).join("")).join("");
    let marks = "";
    segsList.forEach((segs, k) => segs.forEach((s, j) => {
      if (s.c === "C") {
        const prev = segs[j - 1]?.p || s.p;
        marks += `<line x1="${prev[0]}" y1="${prev[1]}" x2="${s.a[0]}" y2="${s.a[1]}" stroke="#3B6FD8" stroke-width="${u}"/>` +
          `<line x1="${s.p[0]}" y1="${s.p[1]}" x2="${s.b[0]}" y2="${s.b[1]}" stroke="#3B6FD8" stroke-width="${u}"/>` +
          ["a", "b"].map((h) => `<circle data-pt="${k},${j},${h}" cx="${s[h][0]}" cy="${s[h][1]}" r="${3 * u}" fill="#fff" stroke="#3B6FD8" stroke-width="${u}"/>`).join("");
      }
      if (s.p) { const on = selPt === `${k},${j},p`;
        marks += `<rect data-pt="${k},${j},p" x="${s.p[0] - 2.5 * u}" y="${s.p[1] - 2.5 * u}" width="${5 * u}" height="${5 * u}" fill="${on ? "#E0483E" : "#222"}"/>`; }
    }));
    svg.innerHTML = others + paths.map((q) => `<path d="${q.d}" fill="${q.fill || "#999"}"${q["fill-opacity"] ? ` fill-opacity="${q["fill-opacity"]}"` : ""} stroke="#E0483E" stroke-width="${u}"/>`).join("") + marks;
  }
  const toPiece = (e) => { const r = $("peEdit").getBoundingClientRect();
    return [view[0] + (e.clientX - r.left) / r.width * view[2], view[1] + (e.clientY - r.top) / r.height * view[3]]; };
  // the piece's paths changed by f(segsList) -> segsList: kept as an edit (not saved), drawn everywhere
  function change(f) {
    const before = pathsOf(item, picked);
    undo.push({ item, i: picked, had: edits[item]?.[picked] ?? null });
    const segsList = f(before.map((q) => parsePath(q.d)));
    const paths = segsList.map((segs, k) => ({ ...before[Math.min(k, before.length - 1)], d: writePath(segs) })).filter((q) => q.d);
    setEdit(item, picked, paths);
  }
  function setEdit(id, i, paths) {
    edits[id] = { ...(edits[id] || {}), [i]: { from: pieceHash(converted(id)[i].d), paths } };
    applyLive(id);
  }
  function applyLive(id) {
    const saved = partOverrides; partOverrides = { ...saved, [id]: { ...(saved[id] || {}), ...(edits[id] || {}) } };
    for (const k of Object.keys(partOverrides[id])) if (partOverrides[id][k] === null) delete partOverrides[id][k];
    replacePieces(id);
    partOverrides = saved;
    if (!playing) draw();
  }
  $("peEdit").addEventListener("pointerdown", (e) => {
    const pt = e.target.dataset?.pt;
    if (!pt || picked === null) return;
    const [k, j, h] = pt.split(","); selPt = h === "p" ? pt : null;
    drag = { k: +k, j: +j, h, from: toPiece(e), started: false };
    $("peEdit").setPointerCapture(e.pointerId);
  });
  $("peEdit").addEventListener("pointermove", (e) => {
    if (!drag) return;
    const at = toPiece(e), dx = at[0] - drag.from[0], dy = at[1] - drag.from[1];
    if (!drag.started) { if (Math.hypot(dx, dy) < view[2] / 440 * 2) return; drag.started = true; change((l) => l); }
    drag.from = at;
    const before = edits[item][picked].paths, segsList = before.map((q) => parsePath(q.d)), s = segsList[drag.k][drag.j];
    const move = (p) => [p[0] + dx, p[1] + dy];
    if (drag.h === "p") {  // a point takes its two handles along
      s.p = move(s.p); if (s.c === "C") s.b = move(s.b);
      const next = segsList[drag.k][drag.j + 1]; if (next?.c === "C") next.a = move(next.a);
    } else s[drag.h] = move(s[drag.h]);
    setEdit(item, picked, segsList.map((segs, k) => ({ ...before[k], d: writePath(segs) })));
    drawEdit();
  });
  $("peEdit").addEventListener("pointerup", () => { const moved = drag?.started; drag = null; drawEdit(); if (moved) { drawAll(); drawTools(); } else drawEdit(); });
  document.addEventListener("keydown", (e) => {
    if (picked === null || !card.contains(document.activeElement) && document.activeElement !== document.body) return;
    if ((e.key === "Delete" || e.key === "Backspace") && selPt) {
      const [k, j] = selPt.split(",").map(Number);
      change((l) => l.map((segs, kk) => {
        if (kk !== k || segs[j].c === "M") return segs;  // (a ring's first point stays: it starts the ring)
        const s = segs.slice(); s.splice(j, 1); return s.filter((x, n) => !(x.c === "Z" && s[n - 1]?.c === "M"));
      }));
      selPt = null; e.preventDefault(); drawAll(); drawEdit(); drawTools();
    } else if ((e.metaKey || e.ctrlKey) && e.key === "z" && undo.length) {
      const u = undo.pop();
      if (u.had) edits[u.item] = { ...(edits[u.item] || {}), [u.i]: u.had };
      else { delete edits[u.item]?.[u.i]; if (edits[u.item] && !Object.keys(edits[u.item]).length) delete edits[u.item]; }
      applyLive(u.item); e.preventDefault(); drawAll(); drawEdit(); drawTools();
    }
  });

  // ---- 저장, 되돌리기, 색, SVG 내보내기 · 교체
  function drawTools() {
    const t = $("peTools");
    if (picked === null) { t.innerHTML = ""; return; }
    const paths = pathsOf(item, picked);
    t.innerHTML = `
      <div class="pe-group"><span>색</span><input type="color" id="peFill" value="${/^#[0-9a-f]{6}$/i.test(paths[0]?.fill || "") ? paths[0].fill : "#999999"}" title="이 조각의 면 색"></div>
      <div class="pe-group"><span>리소스</span>
        <button id="peExport" title="이 조각을 SVG로 내려받습니다(200×280 프레임, 같은 옷의 다른 조각은 ref 그룹에 흐리게). Figma에서 고친 뒤 프레임 그대로 내보내 「SVG 변경하기」로 바꿉니다">SVG 내려받기</button>
        <label><button id="peImportBtn" type="button" title="Figma에서 고친 SVG로 이 조각을 바꿉니다">SVG 변경하기</button><input id="peImport" type="file" accept=".svg,image/svg+xml" hidden></label></div>
      <div class="pe-group"><span>검사</span>
        <button id="peCheck" ${(current(item, picked) || problem) && canSave && canCheck && !checking ? "" : "disabled"} title="${canCheck ? "고친 조각을 Claude가 포즈 그림과 잰 값으로 보고 리포트 카드와 수정 제안을 줍니다(비용이 듭니다)" : "앱에서는 검사하지 않습니다"}">${checking ? "검사 중…" : "Claude 검사"}</button>
        <span class="note" style="margin:0">${problem ? "점검이 찾은 곳을 이 조각에서 고칠 방법을 묻습니다" : "고친 조각만 검사합니다"}</span></div>
      <div class="pe-group"><span>되돌리기</span>
        <button id="peRevert" ${current(item, picked) ? "" : "disabled"} title="이 조각을 자동 변환한 그대로 돌립니다(저장해야 파일에서도 빠집니다)">작업 되돌리기</button>
        <button id="peDiscard" ${changed() ? "" : "disabled"} title="이 옷에서 저장하지 않은 고침을 모두 버립니다">작업 초기화</button></div>
      <div class="pe-group">
        <button id="peSave" class="primary" ${changed() && canSave && !flow?.going ? "" : "disabled"} style="font-weight:600" title="${!canSave ? "스튜디오 서버에서 열어야 저장합니다" : canCheck ? "이 옷의 고친 조각을 저장하고, 페이지에 반영한 뒤 이 옷만 점검합니다" : "이 옷의 고친 조각을 저장합니다"}">수정사항 적용하기</button></div>`;
    $("peFill").oninput = (e) => { const c = e.target.value.toUpperCase();
      change((l) => l); edits[item][picked].paths = edits[item][picked].paths.map((q) => ({ ...q, fill: c }));
      applyLive(item); drawAll(); drawEdit(); };
    $("peFill").onchange = () => drawTools();
    $("peExport").onclick = exportSvg;
    $("peImportBtn").onclick = () => $("peImport").click();
    $("peImport").onchange = async (e) => {
      const f = e.target.files[0]; e.target.value = "";
      if (!f) return;
      const warns = [];
      try {
        const got = svgPaths(await f.text(), warns), was = converted(item)[picked];
        // (the catalog's color kept recolorable: a face painted as the piece was keeps its data-color)
        const paths = got.map((q) => ({ ...q, ...(was["data-color"] && q.fill === (was.fill || "").toUpperCase() ? { "data-color": was["data-color"] } : {}) }));
        undo.push({ item, i: picked, had: edits[item]?.[picked] ?? null });
        setEdit(item, picked, paths);
        $("peWarn").textContent = [...new Set(warns)].join(" · ") + (warns.length ? "" : `${paths.length}개 면으로 바꿨습니다`);
        drawAll(); drawEdit(); drawTools();
        if (canSave && canCheck) check();  // (an SVG put in: checked at once; points moved: by the button)
        return;
      } catch (err) { $("peWarn").textContent = "교체하지 못했습니다: " + err.message; }
      drawAll(); drawEdit(); drawTools();
    };
    $("peRevert").onclick = () => {
      undo.push({ item, i: picked, had: edits[item]?.[picked] ?? null });
      edits[item] = { ...(edits[item] || {}), [picked]: null };
      applyLive(item); drawAll(); drawEdit(); drawTools();
    };
    $("peSave").onclick = () => save();
    $("peCheck").onclick = () => check();
    $("peDiscard").onclick = () => { delete edits[item]; applyLive(item); drawAll(); drawEdit(); drawTools(); $("peWarn").textContent = ""; };
  }
  function exportSvg() {
    const ref = converted(item).map((_, i) => i).filter((i) => i !== picked).map((i) => pathsOf(item, i).map((q) =>
      `<path d="${q.d}" fill="${q.fill || "#999"}"/>`).join("")).join("");
    const mine = pathsOf(item, picked).map((q) => `<path d="${q.d}" fill="${q.fill || "#999"}"${q["fill-opacity"] ? ` fill-opacity="${q["fill-opacity"]}"` : ""}/>`).join("");
    const text = `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="280" viewBox="0 0 200 280">\n` +
      `<g id="ref" opacity="0.25">${ref}</g>\n<g id="piece">${mine}</g>\n</svg>\n`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
    a.download = `${item.replace(/[/#]/g, "_")}_${converted(item)[picked].bone}_${picked}.svg`;
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const api = async (path, method, body) => {
    const r = await fetch(path, method ? { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || r.status);
    return d;
  };
  // all of an item's replaced pieces written at once ({}: every one as converted again); what they were is kept in its history
  async function put(id, pieces) {
    if (OWN) { draftJob = await api("/api/outfit-drafts/parts", "POST", { key: DRAFT.key, v: DRAFT.v, item: id, pieces });
      partOverrides = { ...partOverrides, [id]: draftJob.parts[id] || {} };
      if (parent !== window) parent.postMessage({ type: "draft:noted" }, location.origin); }
    else partOverrides = await api("/api/rig-test/parts", "PUT", { item: id, pieces });
    delete edits[id]; for (let k = undo.length; k--;) if (undo[k].item === id) undo.splice(k, 1);  // (⌘Z: what is not saved)
    replacePieces(id); if (!playing) draw();
    markAdjusted(); drawHistory();
  }
  async function save(pieces) {
    if (saving || flow?.going) return;
    const id = item, before = partOverrides[id] || {};
    pieces ||= Object.fromEntries(Object.entries({ ...before, ...(edits[id] || {}) }).filter(([, o]) => o));
    saving = true; $("peSaved").textContent = "저장 중…";
    let done = false;
    try { await put(id, pieces); $("peSaved").textContent = "저장됨"; done = true; }
    catch (err) { $("peSaved").textContent = "저장 못 함: " + err.message; }
    saving = false; drawAll(); drawEdit(); drawTools();
    if (done) await reflect(id, before);
  }
  // 저장 → 페이지에 반영 → 이 옷만 점검 (외곽선, 확인된 그림) → 확정 (its pictures kept as right) or 되돌리기 (saved as before)
  let flow = null, draftJob = null;  // (a 시안 saved: its check going already, in every pose)
  async function reflectDraft(id, before) {
    const going = (text) => { flow = { id, before, going: true, text }; drawFlow(); drawTools(); };
    try {
      let job = draftJob;
      going("저장했습니다. 모든 포즈를 다시 점검하는 중…");
      while (job.state !== "done" && job.state !== "failed") { await new Promise((ok) => setTimeout(ok, 1000)); job = await api(`/api/jobs/${job.id}`); }
      const d = await api(`/api/outfit-drafts/${DRAFT.key}?v=${DRAFT.v}`);
      if (d.state !== "ready") throw new Error(d.error || "점검이 멈췄습니다");
      const left = d.places.filter((p) => !d.notes.some((n) => n.ok && n.pose === p.pose && n.with === p.with));
      flow = { id, before, text: (left.length ? `볼 곳이 ${left.length}개 남았습니다. ` : "볼 곳이 없습니다. ") + "「포즈별 보기」에서 그림으로 확인하세요." };
    } catch (err) { flow = { id, before, text: "저장은 했지만 점검을 끝내지 못했습니다: " + err.message }; }
    if (!before) { $("peSaved").textContent = "저장 전으로 되돌림"; flow = { ...flow, done: true }; }
    drawFlow(); drawTools();
  }
  async function reflect(id, before) {
    if (OWN) return reflectDraft(id, before);
    if (!canCheck) {
      flow = before && { id, before, text: "저장했습니다. 앱에서는 자동으로 점검하지 않으니 「포즈별 보기」에서 확인하세요." };
      if (!before) $("peSaved").textContent = "저장 전으로 되돌림";
      drawFlow(); drawTools(); return;
    }
    const target = plain(id), say = (text) => { flow = { id, before, going: true, text }; drawFlow(); drawTools(); };
    try {
      say("페이지에 반영하는 중…");
      await api("/api/rig-test/build", "POST", {});
      if (!before) { flow = null; $("peSaved").textContent = "되돌려 저장하고 페이지에 반영함"; }
      else if (target.startsWith("base/")) flow = { id, before, text: "페이지에 반영했습니다. 몸은 옷마다 점검하지 않습니다: 「점검」 탭에서 확인하세요." };
      else {
        say(`${target} 점검을 기다리는 중…`);
        let job = await api("/api/check-runs", "POST", { groups: ["outline", "same"], items: [target] });
        while (job.state !== "done" && job.state !== "failed") {
          await new Promise((ok) => setTimeout(ok, 800));
          job = await api(`/api/jobs/${job.id}`);
          if (job.message) say(job.message);
        }
        if (job.state === "failed") throw new Error(job.failures?.[0]?.error || job.message || "점검 실패");
        const run = await api(`/api/check-runs/${job.result.run}`);
        if (run.failed.length) throw new Error(run.failed[0].error);
        // (the same problem in several poses comes folded in one: each pose's own shown)
        const each = (g) => run.issues.filter((i) => i.group === g && !i.ignored).flatMap((i) => [i, ...(i.also || [])]);
        flow = { id, before, run: run.id, same: each("same"),
                 bad: each("outline").filter((i) => i.new) };
      }
    } catch (err) { flow = { id, before, text: "저장은 했지만 반영이나 점검을 끝내지 못했습니다: " + err.message }; }
    drawFlow(); drawTools(); drawHistory();
  }
  function drawFlow() {
    const box = $("peFlow");
    if (!flow) { box.innerHTML = ""; return; }
    const shot = (i) => `<figure style="margin:0"><img src="/check-runs/${encodeURIComponent(flow.run)}/${esc(i.image)}" alt="" style="max-width:100%;border-radius:6px"><figcaption class="note" style="margin:2px 0 0">${
      esc(i.pose)}: ${esc(i.message)}</figcaption></figure>`;
    box.innerHTML = `<div style="border:1px solid var(--line);border-radius:8px;padding:8px 10px"><b>${esc(OWN ? OWN.name : plain(flow.id))} 저장 후 점검</b>
      ${flow.text ? `<div class="note">${esc(flow.text)}</div>` : `<div>새로 생긴 외곽선 문제 ${flow.bad.length}개 · 기준 그림과 달라진 자세 ${flow.same.length}개</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;margin:8px 0">${[...flow.bad, ...flow.same].map(shot).join("")}</div>`}
      ${flow.going ? "" : `<button id="peKeep" class="primary" ${flow.same?.length ? "" : "hidden"} title="지금 그림을 이 옷의 점검 기준으로 저장합니다">확정 (기준 그림으로 저장)</button>
        <button id="peBack" ${flow.done ? "hidden" : ""} title="이번에 저장하기 전의 조각으로 되돌려 저장합니다">이번 저장 되돌리기</button>`}</div>`;
    if (flow.going) return;
    $("peKeep").onclick = async () => {
      $("peKeep").disabled = $("peBack").disabled = true;
      try { await api("/api/check-base", "PUT", { run: flow.run }); flow = null; $("peSaved").textContent = "확정함: 점검 기준으로 저장됨"; }
      catch (err) { flow = { ...flow, text: "기준으로 저장하지 못했습니다: " + err.message }; }
      drawFlow();
    };
    $("peBack").onclick = async () => {
      const { id, before } = flow;
      $("peKeep").disabled = $("peBack").disabled = true;
      try { await put(id, before); } catch (err) { flow = { ...flow, text: "되돌리지 못했습니다: " + err.message }; drawFlow(); return; }
      drawAll(); drawEdit(); await reflect(id, null);
    };
  }
  // the item's saves (GET /api/rig-test/part-history: what its pieces were before each), one put back; or all as converted
  async function drawHistory() {
    const id = item, box = $("peWhole");
    if (!canSave) { box.innerHTML = ""; return; }
    let past = [];
    try { past = await api(`/api/rig-test/part-history?item=${encodeURIComponent(id)}`); } catch { /* (the list only) */ }
    if (id !== item) return;
    const when = (t) => new Date(t * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const saved = Object.keys(partOverrides[id] || {}).length;
    box.innerHTML = `<div class="pe-group"><span>옷 전체</span>
      <button id="peAllBack" ${saved ? "" : "disabled"} title="저장한 조각 수정을 모두 빼고 자동 변환한 그대로 저장합니다(저장 이력에서 다시 불러올 수 있습니다)">전체 되돌리기${saved ? ` (${saved}개)` : ""}</button>
      <select id="pePast" ${OWN ? 'style="display:none"' : ""} aria-label="저장 이력" ${past.length ? "" : "disabled"}><option value="">저장 이력 ${past.length}개</option>${
        past.map((h, k) => `<option value="${k}">${when(h.at)} 저장하기 전: 고친 조각 ${Object.keys(h.pieces).length}개</option>`).join("")}</select></div>`;
    $("peAllBack").onclick = () => save({});
    $("pePast").onchange = (e) => { if (e.target.value !== "") save(past[+e.target.value].pieces); };
  }

  // ---- Claude 검사 (POST /api/rig-test/parts/check, pipeline/part_check.py): the piece measured and drawn (before and
  // now; the outfit in poses), asked as a job; the report card shown with each fix to apply (as an edit: not saved)
  const flat = (segs) => { const rings = []; let ring = null;  // (curves by their points: enough for areas and boxes)
    for (const s of segs) { if (s.c === "M") { ring = [s.p]; rings.push(ring); } else if (s.c === "Z") ring = null;
      else if (ring) { if (s.c === "C") for (let t = 0.25; t < 1; t += 0.25) { const u = 1 - t, l = ring[ring.length - 1];
        ring.push([0, 1].map((k) => u * u * u * l[k] + 3 * u * u * t * s.a[k] + 3 * u * t * t * s.b[k] + t * t * t * s.p[k])); }
        ring.push(s.p); } }
    return rings; };
  function measure(paths) {
    const segs = paths.map((q) => parsePath(q.d)), rings = segs.flatMap(flat), pts = rings.flat();
    const area = rings.reduce((a, r) => a + Math.abs(r.reduce((s, p, i) => { const q = r[(i + 1) % r.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2, 0);
    const bb = bboxOf(segs.flat());
    return { box: bb.map((v) => +v.toFixed(2)), area: +area.toFixed(1), rings: rings.length,
             points: segs.reduce((n, s) => n + s.filter((x) => x.p).length, 0),
             fills: [...new Set(paths.map((q) => (q.fill || "").toUpperCase()))],
             outside: pts.filter(([x, y]) => x < 0 || y < 0 || x > 200 || y > 280).length,
             tiny: rings.filter((r) => Math.abs(r.reduce((s, p, i) => { const q = r[(i + 1) % r.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2 < 0.5).length };
  }
  function facts() {
    const p = converted(item)[picked], pv = RIG.pivots[p.bone], child = Object.entries(RIG.bones).find(([, b]) => b.parent === p.bone);
    return { item, index: picked, bone: p.bone, label: LABEL[p.bone] || p.bone, colorSlot: p["data-color"] || null,
             joint: pv ? pv.map((v) => +v.toFixed(2)) : null, childJoint: child && RIG.pivots[child[0]] ? RIG.pivots[child[0]].map((v) => +v.toFixed(2)) : null,
             before: measure([converted(item)[picked]]), now: measure(pathsOf(item, picked)),
             others: converted(item).length - 1, poses: posesOf(), ...(problem ? { problem: { pose: problem.pose, says: problem.says, at: problem.at, ...shortD() } } : {}) };
  }
  // 시안: what its check found (AI에게 맡기기), and the piece as drawn when it is short enough to send
  let problem = null;
  const shortD = () => { const d = pathsOf(item, picked).map((q) => q.d).join(" "); return d.length < 3500 ? { d } : {}; };
  const posesOf = () => (problem ? [problem.pose, ...posesShot.filter((n) => n !== problem.pose).slice(0, 3)] : posesShot);
  // the piece whose outline, as posed on the left, passes nearest the place: its bone's 바탕 (else its largest)
  function nearest([x, y]) {
    const root = $("rig").getScreenCTM().inverse(), bones = new Set(converted(item).map((p) => p.bone));
    let best = [Infinity, converted(item)[0].bone];
    for (const g of $("rig").querySelectorAll("[data-v2]")) if (bones.has(g.dataset.v2)) for (const el of g.querySelectorAll("path")) {
      if (el.closest("defs, clipPath, mask")) continue;
      const m = root.multiply(el.getScreenCTM()), len = el.getTotalLength();
      for (let i = 0; i <= 100; i++) { const p = el.getPointAtLength(len * i / 100).matrixTransform(m), far = Math.hypot(p.x - x, p.y - y);
        if (far < best[0]) best = [far, g.dataset.v2]; }
    }
    const mine = converted(item).map((p, i) => ({ i, p })).filter(({ p }) => p.bone === best[1]);
    return (mine.find(({ p }) => p.base) || mine.sort((a, b) => measure([b.p]).area - measure([a.p]).area)[0]).i;
  }
  // (what: {pose, with, at, says, ai}, the pose on show already)
  function mend(what) {
    problem = what.ai ? what : null;
    if (what.at.length) pick(nearest(what.at[0]));
    if (what.ai) check();
  }
  const posesShot = POSE_NAMES.filter((n) => !/^(팔짱|뒷짐)$/.test(n)).slice(0, 4);
  // an SVG drawn to a PNG (base64), w × h
  const png = (markup, w, h) => new Promise((ok, no) => {
    const img = new Image();
    img.onload = () => { const c = document.createElement("canvas"); c.width = w; c.height = h;
      const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h);
      ok(c.toDataURL("image/png").split(",")[1]); };
    img.onerror = () => no(new Error("그림을 만들지 못했습니다"));
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(markup);
  });
  function pictures() {
    const p = converted(item)[picked], view_ = (() => { const bb = bboxOf([...pathsOf(item, picked), p].flatMap((q) => parsePath(q.d)));
      const s = Math.max(bb[2] - bb[0], bb[3] - bb[1]) * 1.6 + 6; return [(bb[0] + bb[2]) / 2 - s / 2, (bb[1] + bb[3]) / 2 - s / 2, s, s]; })();
    const faint = converted(item).map((_, i) => i).filter((i) => i !== picked).map((i) => pathsOf(item, i).map((q) => `<path d="${q.d}" fill="${q.fill || "#999"}" opacity="0.25"/>`).join("")).join("");
    const one = (paths) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${view_.join(" ")}">${faint}${paths.map((q) => `<path d="${q.d}" fill="${q.fill || "#999"}" stroke="#E0483E" stroke-width="${view_[2] / 300}"/>`).join("")}</svg>`;
    wear(item);
    const shot = posesOf(), rings = (problem?.at || []).map(([x, y]) => `<circle cx="${+x}" cy="${+y}" r="7" fill="none" stroke="#ff00c8" stroke-width="1.2"/>`).join("");
    const cells = shot.map((n, k) => `<g transform="translate(${k * 200} 0)">${rigSvg(poseNamed(n))}${k ? "" : rings}</g>`).join("");
    const poses = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${shot.length * 200} 280">${cells}</svg>`;
    // (the side by side drawn in two steps: an <image> of an SVG inside an SVG is drawn only once loaded)
    return Promise.all([Promise.all([png(one([p]), 512, 512), png(one(pathsOf(item, picked)), 512, 512)]), png(poses, shot.length * 300, 420)])
      .then(async ([[a, b], ps]) => {
        const joined = await new Promise((ok) => { const c = document.createElement("canvas"); c.width = 1024; c.height = 512;
          const g = c.getContext("2d"); let n = 0;
          [a, b].forEach((src, k) => { const im = new Image(); im.onload = () => { g.drawImage(im, k * 512, 0); if (++n === 2) ok(c.toDataURL("image/png").split(",")[1]); };
            im.src = "data:image/png;base64," + src; }); });
        return { piece: { mediaType: "image/png", data: joined }, poses: { mediaType: "image/png", data: ps } };
      });
  }
  async function check() {
    if (checking || picked === null) return;
    checking = true; report = { waiting: "Claude가 조각을 보는 중…" }; drawTools(); drawReport();
    const at = { item, i: picked };
    try {
      const body = { facts: facts(), images: await pictures() };
      const r = await fetch("/api/rig-test/parts/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      let job = await r.json();
      if (!r.ok) throw new Error(job.error || r.status);
      while (job.state !== "done" && job.state !== "failed") {
        await new Promise((ok) => setTimeout(ok, 800));
        job = await (await fetch(`/api/jobs/${job.id}`)).json();
        if (job.message && report?.waiting) { report = { waiting: job.message }; drawReport(); }
      }
      if (job.state === "failed") throw new Error(job.failures?.[0]?.error || job.message || "검사 실패");
      if (at.item === item && at.i === picked) report = { ...job.result.report, dropped: job.result.dropped, usage: job.result.usage };
    } catch (err) {
      if (at.item === item && at.i === picked) report = { failed: err.message };
    }
    checking = false; drawTools(); drawReport();
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const VERDICT = { ok: ["문제 없음", "#3E9E5A"], check: ["확인 필요", "#C98A00"], bad: ["고쳐야 함", "#C0392B"] };
  const SEVERITY = { high: ["높음", "#C0392B"], mid: ["중간", "#C98A00"], low: ["낮음", "#888"] };
  function drawReport() {
    const box = $("peReport");
    if (!report) { box.innerHTML = ""; return; }
    if (report.waiting) { box.innerHTML = `<div class="note">${esc(report.waiting)}</div>`; return; }
    if (report.failed) { box.innerHTML = `<div class="warn" style="font-weight:400">검사하지 못했습니다: ${esc(report.failed)}</div>`; return; }
    const [vl, vc] = VERDICT[report.verdict] || VERDICT.check;
    box.innerHTML = `<div style="border:1px solid var(--line);border-radius:8px;padding:8px 10px">
      <div><b style="color:#fff;background:${vc};border-radius:4px;padding:1px 6px">${vl}</b> <span>${esc(report.summary)}</span></div>
      ${report.issues.map((it, k) => { const [sl, sc] = SEVERITY[it.severity] || SEVERITY.mid;
        return `<div style="margin-top:6px;padding-top:6px;border-top:1px solid #f0f0ee"><b style="color:${sc}">${sl}</b> <b>${esc(it.title)}</b>
          <div style="color: var(--muted);font-size:13px">${esc(it.detail)}</div>
          ${it.fix ? `<button data-fix="${k}" ${it.applied ? "disabled" : ""}>${it.applied ? "반영함" : "반영: " + esc(it.fix.label)}</button>` : ""}</div>`; }).join("")}
      ${report.dropped ? `<div class="note">쓸 수 없는 제안 ${report.dropped}개는 뺐습니다.</div>` : ""}
      <div class="note" style="margin-top:4px">반영한 것은 저장 전까지 시험입니다(⌘Z로 되돌림). 반영한 뒤 다시 검사할 수 있습니다.</div></div>`;
    box.querySelectorAll("button[data-fix]").forEach((b) => b.onclick = () => applyFix(+b.dataset.fix));
  }
  // a fix of the report as an edit of the piece picked (undoable, not saved)
  function applyFix(k) {
    const it = report.issues[k], f = it.fix;
    if (!f || picked === null) return;
    if (f.op === "revert") {
      undo.push({ item, i: picked, had: edits[item]?.[picked] ?? null });
      edits[item] = { ...(edits[item] || {}), [picked]: null }; applyLive(item);
    } else if (f.op === "fill") {
      change((l) => l); edits[item][picked].paths = edits[item][picked].paths.map((q) => ({ ...q, fill: f.color })); applyLive(item);
    } else if (f.op === "paths") {
      undo.push({ item, i: picked, had: edits[item]?.[picked] ?? null });
      const was = pathsOf(item, picked)[0] || {};
      setEdit(item, picked, [{ ...was, d: writePath(parsePath(f.d)) }]);
    } else {
      const bb = bboxOf(pathsOf(item, picked).flatMap((q) => parsePath(q.d))), mid = [(bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2];
      const g = f.op === "move" ? (p) => [p[0] + f.dx, p[1] + f.dy] : (p) => [mid[0] + (p[0] - mid[0]) * f.factor, mid[1] + (p[1] - mid[1]) * f.factor];
      change((l) => l.map((segs) => mapSegs(segs, g)));
    }
    it.applied = true;
    drawAll(); drawEdit(); drawTools(); drawReport();
  }

  const show = (id) => { item = keyOf(id); picked = null; report = null; drawReport(); drawAll(); drawEdit(); drawAbout(); drawTools(); drawHistory(); };
  // 상의 and 하의: a picker each; the one whose button is pressed is edited (picking in a list presses its button)
  let slot = EDIT_ITEMS[0].startsWith("bottom/") ? "peBottom" : "peTop";
  const choose = (s) => {
    slot = s;
    document.querySelectorAll("#partsCard [data-slot]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.slot === s));
    wear($(s).value); show($(s).value);
  };
  for (const s of ["peTop", "peBottom"]) $(s).oninput = () => choose(s);
  document.querySelectorAll("#partsCard [data-slot]").forEach((b) => b.onclick = () => { if (b.dataset.slot !== slot) choose(b.dataset.slot); });
  // (another outfit or width worn: each picker follows its own, the card the one edited; a body piece edited stays)
  for (const el of ["outfitV2", "outfitV2Bottom", "hipMode", "hipDefault"]) $(el).addEventListener(el === "hipDefault" ? "click" : "input", () => {
    for (const [s, outfit] of [["peTop", "outfitV2"], ["peBottom", "outfitV2Bottom"]]) {
      const id = $(s).value, worn = s === slot && id.startsWith("base/") ? id : $(outfit).value;
      if (!worn || !EDIT_ITEMS.includes(worn)) continue;
      $(s).value = worn;
      if (s === slot && (worn !== id || keyOf(worn) !== item)) show(worn);
    }
  });
  $("peApart").oninput = (e) => { apart = +e.target.value; drawAll(); };
  window.addEventListener("beforeunload", (e) => { if (Object.keys(edits).length) { e.preventDefault(); e.returnValue = ""; } });
  // the saved ones as the studio has them now (the page was built from the file as it was then)
  savedReads.push(fetch("/api/rig-test/parts").then((r) => r.ok ? r.json() : Promise.reject())
    .then((got) => {
      canSave = !!got.canSave && !DRAFT?.confirmed; canCheck = !!got.canCheck; partOverrides = { ...got.saved, ...DRAFT?.parts };
      for (const it of PARTS_V2) replacePieces(it.id);
      if (!canSave) $("peSaved").textContent = OWN ? "확정한 시안: 보기만" : "보기만(스튜디오에서 열면 저장)";
      if (!playing) draw(); drawAll(); drawTools(); drawHistory();
    })
    .catch(() => { $("peSaved").textContent = "보기만(스튜디오에서 열면 저장)"; }));
  drawAll();
  window.partsEdit = { mend, picked: () => picked, svgPaths, parsePath, writePath, pick, facts: () => facts(), report: () => report, setItem: (id) => { const s = /^(bottom\/|base\/legs)/.test(id) ? "peBottom" : "peTop"; $(s).value = id; choose(s); }, item: () => item, flow: () => flow,
                       edits: () => edits, overrides: () => partOverrides };
})();
