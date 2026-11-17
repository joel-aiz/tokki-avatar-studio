// Avatar Studio (모션 만들기's preview overlay: the new graphics of the plan card drawn over the avatar at rest to drag,
// the mark picked in the 기호 칸, the boxes of the parts in 고칠 범위 and 「사용자 설정」's box). One of the studio's
// scripts, loaded after create.js and plan.js: it uses what they declare (createPlan, planMakeMark, renderPlan,
// createMarks, PART_NAMES, ANCHOR_NAMES, the area of 「사용자 설정」…), and they call renderBriefOverlay (which draws
// that area when no card is open), toBrief, fromBrief, overlayItems and briefFace.
"use strict";

  // While the plan card with graphics new in its plan is open (plan.js: planHoldsPreview; not while 「모션 재생」 plays the
  // draft shown) the preview stands at rest and those graphics are drawn over it
  // (an effect's area as a dashed box, a mark as a circle of its size), to drag; what is drawn is kept from the nearest
  // anchor in r (toBrief), so it hangs on another face in the same proportion
  let briefDrag = null;  // a drag on the preview: {i, how: "move"|"corner"|"draw"|"place", corner, from, start, px} (canvas px)

  const BRIEF_COORD = 8, BRIEF_REACH = 20;    // |at|, |box| in r (motion_graphics.COORD; motion_brief.REACH)
  // a mark's sizes in r (motion_brief.size_target, the reference face's): the face's own are used, these only when the
  // server could not give the face
  const BRIEF_SIZES = new Map([["half", 1.732], ["mark", 3.464], ["double", 6.928], ["head", 13.252]]);
  const BRIEF_OWN = "own";  // (motion_brief.OWN: a mark as it is drawn, not resized; it has no size in r)

  const briefSize = (size, face) => {
    const own = face?.sizes && Object.hasOwn(face.sizes, size) ? Number(face.sizes[size]) : NaN;
    return Number.isFinite(own) ? own : BRIEF_SIZES.get(size) || BRIEF_SIZES.get("mark");
  };
  const briefAnchor = (face, a) => (face?.anchors && ANCHOR_NAMES.has(a) && Object.hasOwn(face.anchors, a) ? face.anchors[a] : null);

  // ---- the places: canvas px <-> the plan's (an anchor, and r from it; y down)
  // a box drawn ([x0, y0, x1, y1] canvas px: an effect's area) or a circle's centre ([x, y]: a mark's place) as the
  // plan keeps it: the anchor nearest its centre, and the box ({anchor, box}) or the place ({anchor, at}) in r from it
  // (within the limits the server takes)
  function toBrief(px, face, kind = px.length === 4 ? "effect" : "mark") {
    const [cx, cy] = px.length === 4 ? [(px[0] + px[2]) / 2, (px[1] + px[3]) / 2] : px;
    let anchor = null, best = Infinity;
    for (const a of ANCHOR_NAMES.keys()) {
      const p = briefAnchor(face, a);
      if (!p) continue;
      const d = Math.hypot(cx - p[0], cy - p[1]);
      if (d < best) { best = d; anchor = a; }
    }
    const [ax, ay] = briefAnchor(face, anchor), r = face.r;
    const inR = (v, o, lim) => Math.round(Math.min(Math.max((v - o) / r, -lim), lim) * 1000) / 1000;
    if (kind === "effect") {
      return { anchor, box: [inR(px[0], ax, BRIEF_REACH), inR(px[1], ay, BRIEF_REACH), inR(px[2], ax, BRIEF_REACH),
                             inR(px[3], ay, BRIEF_REACH)] };
    }
    return { anchor, at: [inR(cx, ax, BRIEF_COORD), inR(cy, ay, BRIEF_COORD)] };
  }
  // a graphic of the plan in canvas px: an effect's box [x0, y0, x1, y1], a mark's centre [x, y]; null without its anchor
  function fromBrief(g, face) {
    const a = briefAnchor(face, g.anchor);
    if (!a) return null;
    const [ax, ay] = a, r = face.r;
    if (g.kind === "effect") return [ax + g.box[0] * r, ay + g.box[1] * r, ax + g.box[2] * r, ay + g.box[3] * r];
    return [ax + g.at[0] * r, ay + g.at[1] * r];
  }
  // what the preview draws: the graphics new in the plan ({i, name, kind, px, radius (a mark's circle, px)}), the
  // effects' boxes first and the marks' circles over them (so a circle in a box can still be taken). own: {name: its
  // size in r, corner to corner} of a graphic drawn as it is (size "own": the mark brought in), its circle that big
  function overlayItems(plan, face, fresh, own = new Map()) {
    if (!face) return [];
    const across = (g) => (g.size === BRIEF_OWN && own.has(g.name) ? own.get(g.name) : briefSize(g.size, face));
    const items = plan.graphics.map((g, i) => ({ i, name: g.name, kind: g.kind, px: fromBrief(g, face),
                                                  radius: g.kind === "mark" ? across(g) * face.r / 2 : 0 }))
      .filter((it) => it.px && fresh.includes(it.name));
    return [...items.filter((it) => it.kind === "effect"), ...items.filter((it) => it.kind !== "effect")];
  }

  // ---- the mark brought in (기호 under the base: create.js's createMark), drawn from its shapes (in r from its anchor,
  // y down; the studio's palette colours from the reference record, never the AI's words)
  const MARK_COLOR = /^#[0-9A-Fa-f]{6}$/, MARK_D = /^[MLCQZ0-9 .,-]+$/;  // (motion_graphics._write_d: absolute, 2 decimals)
  // the box around a mark's shapes in r ([x0, y0, x1, y1]; a path's control points hold its curves; a line's half width
  // around it: motion_graphics._shape_box), null with none
  function markExtent(shapes) {
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    const take = (ax, ay, bx, by, pad) => {
      x0 = Math.min(x0, ax - pad); y0 = Math.min(y0, ay - pad); x1 = Math.max(x1, bx + pad); y1 = Math.max(y1, by + pad);
    };
    for (const s of Array.isArray(shapes) ? shapes : []) {
      const pad = typeof s?.stroke === "string" && Number.isFinite(s.width) ? s.width / 2 : 0;
      if (s?.type === "path" && typeof s.d === "string") {
        const n = (s.d.match(/-?\d*\.?\d+/g) || []).map(Number);
        for (let i = 0; i + 1 < n.length; i += 2) take(n[i], n[i + 1], n[i], n[i + 1], pad);
      } else if ((s?.type === "circle" || s?.type === "ellipse") && Number.isFinite(s.cx) && Number.isFinite(s.cy)) {
        const [rx, ry] = s.type === "circle" ? [s.r, s.r] : [s.rx, s.ry];
        if (Number.isFinite(rx) && Number.isFinite(ry)) take(s.cx - rx, s.cy - ry, s.cx + rx, s.cy + ry, pad);
      }
    }
    return x1 >= x0 && y1 >= y0 ? [x0, y0, x1, y1] : null;
  }
  // where a mark is drawn on a face: {x, y, k}, the px its anchor's point goes to and the px of one r (null without its
  // anchor or shapes). At its own anchor, its own size; in a box ([x0, y0, x1, y1] px) its extent fitted to the box,
  // grown or shrunk (as the server seats it in 「사용자 설정」's box), in the middle; at a centre ([x, y] px) its extent's
  // middle there, at the plan's size name (null: its own): corner to corner, "head" across x (motion_brief._mark_size)
  function markAt(m, face, { box = null, centre = null, size = null } = {}) {
    const e = markExtent(m?.shapes);
    if (!e || !face) return null;
    const [mx, my] = [(e[0] + e[2]) / 2, (e[1] + e[3]) / 2], [w, h] = [Math.max(e[2] - e[0], 1e-6), Math.max(e[3] - e[1], 1e-6)];
    if (box) {
      const k = Math.min((box[2] - box[0]) / w, (box[3] - box[1]) / h);
      return { x: (box[0] + box[2]) / 2 - k * mx, y: (box[1] + box[3]) / 2 - k * my, k };
    }
    if (centre) {
      const k = face.r * (size ? briefSize(size, face) / (size === "head" ? w : Math.hypot(w, h)) : 1);
      return { x: centre[0] - k * mx, y: centre[1] - k * my, k };
    }
    const a = briefAnchor(face, m.anchor);
    return a ? { x: a[0], y: a[1], k: face.r } : null;
  }
  // the mark's shapes as svg, placed (at: markAt; none: ""). It takes no pointer: the box and the circles under and over
  // it are dragged as they are. A shape not of the cleaned form (a path's d, a palette colour, numbers) is left out
  function markSvg(m, at) {
    if (!at) return "";
    const shapes = (Array.isArray(m?.shapes) ? m.shapes : []).map((s) => {
      const op = Number.isFinite(s?.opacity) ? s.opacity : 1;
      let geo;
      if (s?.type === "path" && typeof s.d === "string" && MARK_D.test(s.d)) geo = `<path d="${s.d}"`;
      else if (s?.type === "circle" && [s.cx, s.cy, s.r].every(Number.isFinite)) geo = `<circle cx="${s.cx}" cy="${s.cy}" r="${s.r}"`;
      else if (s?.type === "ellipse" && [s.cx, s.cy, s.rx, s.ry].every(Number.isFinite)) {
        geo = `<ellipse cx="${s.cx}" cy="${s.cy}" rx="${s.rx}" ry="${s.ry}"`;
      } else return "";
      if (MARK_COLOR.test(s.fill)) return `${geo} fill="${s.fill}" fill-opacity="${op}"/>`;
      if (MARK_COLOR.test(s.stroke) && Number.isFinite(s.width)) {
        return `${geo} fill="none" stroke="${s.stroke}" stroke-width="${s.width}" stroke-opacity="${op}" ` +
          `stroke-linecap="round" stroke-linejoin="round"/>`;
      }
      return "";
    });
    return `<g class="mark-pick" pointer-events="none" transform="translate(${at.x.toFixed(2)} ${at.y.toFixed(2)}) ` +
      `scale(${at.k.toFixed(4)})">${shapes.join("")}</g>`;
  }
  // the mark a card's make goes with ({label, name, anchor, shapes}: the 기호 칸's, planMakeMark), null with none
  const briefMark = (p) => { const m = p ? planMakeMark(p) : ""; return (m && createMarks?.get(m)) || null; };
  // {name: size in r} of that mark, for its circle while it is drawn as it is (overlayItems)
  function briefOwnSizes(p) {
    const m = briefMark(p), e = m ? markExtent(m.shapes) : null;
    return new Map(e ? [[m.name, Math.hypot(e[2] - e[0], e[3] - e[1])]] : []);
  }
  const briefFace = (f) => (f && Array.isArray(f.canvas) && f.canvas.length === 2 && f.canvas.every((v) => v > 0) &&
    Number(f.r) > 0 && f.anchors && typeof f.anchors === "object" &&
    [...ANCHOR_NAMES.keys()].some((a) => Array.isArray(briefAnchor(f, a))) ? f : null);  // (an anchor at least, for toBrief)

  // ---- the preview: the new graphics over the avatar at rest (an svg the size of the preview, in canvas px). With no
  // card open, the area of 「사용자 설정」 instead (the card's boxes take the preview while it is open)
  const overlayNum = (v) => Number(v).toFixed(1);
  // a dashed box ([x0, y0, x1, y1] px) named, its corners to pull (data: the attributes that say whose it is)
  function overlayBox(px, name, data, cls) {
    const n = overlayNum, [x0, y0, x1, y1] = px, ty = y0 > 24 ? y0 - 7 : y0 + 19;
    const corners = [["nw", x0, y0], ["ne", x1, y0], ["sw", x0, y1], ["se", x1, y1]].map(([c, x, y]) =>
      `<rect class="brief-corner ${c}" data-act="corner" data-corner="${c}" ${data} x="${n(x - 7)}" y="${n(y - 7)}" width="14" height="14"/>`);
    return `<g class="brief-item effect${cls}"><rect class="brief-box" data-act="move" ${data} x="${n(x0)}" y="${n(y0)}" ` +
      `width="${n(x1 - x0)}" height="${n(y1 - y0)}"/><text class="brief-name" x="${n(x0 + 4)}" y="${n(ty)}">${esc(name)}</text>` +
      `${corners.join("")}</g>`;
  }
  // The mark brought in is drawn under its own circle or box (where it is dragged to, at the size chosen)
  function renderBriefOverlay() {
    const box = $("brief-overlay"), p = createPlan;
    if (!p) { renderAreaOverlay(box); return; }
    // (none while the draft plays under the card: 「모션 재생」, or a card with no new graphics, planHoldsPreview)
    box.hidden = !p.face || mode !== "create" || !planHoldsPreview();
    box.classList.toggle("view", false);
    if (box.hidden) { box.innerHTML = ""; return; }
    const [w, h] = p.face.canvas, n = overlayNum, m = briefMark(p);
    const items = overlayItems(p.plan, p.face, p.fresh, briefOwnSizes(p)).map((it) => {
      const px = briefDrag?.i === it.i && briefDrag.px ? briefDrag.px : it.px;
      const lit = p.picked === it.name ? " picked" : "";
      const g = p.plan.graphics[it.i];
      const drawn = m && it.name === m.name ? markSvg(m, it.kind === "effect" ? markAt(m, p.face, { box: px })
        : markAt(m, p.face, { centre: px, size: g.size === BRIEF_OWN ? null : g.size })) : "";
      if (it.kind === "effect") return drawn + overlayBox(px, it.name, `data-g="${it.i}"`, lit);
      const [x, y] = px, ty = y - it.radius > 24 ? y - it.radius - 7 : y + it.radius + 19;
      return `${drawn}<g class="brief-item mark${lit}"><circle class="brief-dot" data-act="move" data-g="${it.i}" cx="${n(x)}" cy="${n(y)}" ` +
        `r="${n(it.radius)}"/><text class="brief-name" x="${n(x)}" y="${n(ty)}" text-anchor="middle">${esc(it.name)}</text></g>`;
    });
    box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="새 그림의 자리와 영역">${items.join("")}</svg>`;
  }
  // the box of 기호 on a face ([x0, y0, x1, y1] px): the square of the middle existing mark's size (face.sizes.mark, in r)
  // around the marks' place (the spot anchor), where a mark of the base is drawn; null without that anchor
  function markPlaceBox(face) {
    const at = briefAnchor(face, "spot");
    if (!at) return null;
    const half = (briefSize("mark", face) * face.r) / 2;
    return [at[0] - half, at[1] - half, at[0] + half, at[1] + half];
  }
  // the boxes of the parts in 고칠 범위 (scopeBoxParts) on the avatar at rest: a green line each piece (one eye, one
  // cheek), the part named on its first in a green tag (above the box, below it when there is no room); 기호 at the
  // marks' place (markPlaceBox). With every part ticked one box around them all instead, named 전체. None drawn for a
  // piece that is not four numbers with an area
  const SCOPE_TAG = 20, SCOPE_TAG_PAD = 5;  // (the tag's font size and padding, canvas px: as the CSS's .scope-name)
  const SCOPE_BIG = new Set(["head", "body"]);
  const isPiece = (b) => Array.isArray(b) && b.length === 4 && b.every(Number.isFinite) && b[2] > b[0] && b[3] > b[1];
  function scopeBoxesSvg(parts, face) {
    const n = overlayNum, rects = [], tags = [];
    const piecesOf = (p) => (p === "mark" ? [markPlaceBox(face)]
      : parts && Object.hasOwn(parts, p) && Array.isArray(parts[p]) ? parts[p] : []).filter(isPiece);
    let groups = scopeBoxParts().map((p) => [PART_NAMES.get(p) || p, piecesOf(p), p]);
    if (SCOPE_PARTS.every((p) => createScopeParts.has(p))) {
      const all = groups.flatMap(([, pieces]) => pieces);
      groups = all.length ? [["전체", [[Math.min(...all.map((b) => b[0])), Math.min(...all.map((b) => b[1])),
                                        Math.max(...all.map((b) => b[2])), Math.max(...all.map((b) => b[3]))]], "all"]] : [];
    }
    for (const [name, pieces, p] of groups) {
      // (고개 and 몸 in their own colour: their big boxes hold the others', CSS's [data-big])
      const big = SCOPE_BIG.has(p) ? ' data-big="1"' : "";
      let named = false;
      for (const b of pieces) {
        rects.push(`<rect class="scope-rect" x="${n(b[0])}" y="${n(b[1])}" width="${n(b[2] - b[0])}" height="${n(b[3] - b[1])}"${big}/>`);
        if (!named) {
          const h = SCOPE_TAG + SCOPE_TAG_PAD;
          const w = [...name].length * SCOPE_TAG + 2 * SCOPE_TAG_PAD;  // (a Hangul letter about as wide as the font is tall)
          const y = b[1] >= h ? b[1] - h : b[3];
          tags.push(`<rect class="scope-tag" x="${n(b[0])}" y="${n(y)}" width="${n(w)}" height="${n(h)}" rx="4"${big}/>` +
            `<text class="scope-name" x="${n(b[0] + SCOPE_TAG_PAD)}" y="${n(y + h - SCOPE_TAG_PAD - 1)}">${esc(name)}</text>`);
        }
        named = true;
      }
    }
    // (the tags over every line: a big part's line, the head's, does not cross a small one's name)
    return rects.length ? `<g class="scope-boxes" pointer-events="none">${rects.join("")}${tags.join("")}</g>` : "";
  }
  // with no card: the boxes of the parts in 고칠 범위 and 「사용자 설정」's one box over the avatar (none drawn yet: an
  // empty svg to draw on), both only while 박스 표시 is on, and the mark picked (at its anchor, in the box when one is
  // drawn, shown or not), under them; hidden when none is there or the avatar's face is not had. With no 「사용자 설정」
  // box to draw it takes no pointer (class "view": the preview under it as it is). The mark is not drawn over a draft
  // played: the draft plays the mark brought in, the still picture would sit over it
  function renderAreaOverlay(box) {
    const f = mode === "create" ? createAreaFace?.face : null, on = createAreaOn && createBoxesShown && !!f;
    const m = f && !createPlaying ? pickedMark() : null;
    const parts = f && createBoxesShown ? scopeBoxesSvg(createAreaFace.parts, f) : "";
    box.hidden = !on && !m && !parts;
    box.classList.toggle("view", !on);
    if (box.hidden) { box.innerHTML = ""; return; }
    const [w, h] = f.canvas, px = createAreaOn ? areaPx() : null;
    const label = on ? "사용자 설정 박스" : parts ? "고칠 범위의 부위" : "가져온 기호";
    box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${label}">` +
      `${m ? markSvg(m, markAt(m, f, { box: px })) : ""}${parts}` +
      `${on && px ? overlayBox(px, "사용자 설정", `data-area="1"`, " picked area") : ""}</svg>`;
  }
  // a pointer on the preview, in canvas px (hit: the dataset of the box, circle or corner it went down on; null for an
  // empty place). Down on a graphic takes it (picked); on an empty place, with an effect picked, draws its area anew,
  // with a mark picked, puts it there. Let go, what was dragged is kept as the plan keeps it (toBrief); a click that
  // moved nothing leaves the graphic as it was
  function briefPointer(what, pt, hit) {
    const p = createPlan;
    if (!p?.face) return;
    const graphics = p.plan.graphics;
    if (what === "down") {
      const i = hit ? Number(hit.g) : -1, g = graphics[i];
      if (g && p.fresh.includes(g.name) && (hit.act === "move" || hit.act === "corner")) {
        p.picked = g.name;
        briefDrag = { i, how: hit.act, corner: hit.corner, from: pt, start: fromBrief(g, p.face), px: null };
      } else {
        const pi = graphics.findIndex((x) => x.name === p.picked && p.fresh.includes(x.name));
        if (pi >= 0) briefDrag = { i: pi, how: graphics[pi].kind === "effect" ? "draw" : "place", from: pt, start: null, px: null };
      }
      if (briefDrag?.how === "place") briefDrag.px = pt;
      renderPlan();
      renderBriefOverlay();
      return;
    }
    const d = briefDrag;
    if (!d) return;
    const [dx, dy] = [pt[0] - d.from[0], pt[1] - d.from[1]];
    d.px = dragPx(d, pt);
    if (what !== "up") { renderBriefOverlay(); return; }
    briefDrag = null;
    const g = graphics[d.i];
    const moved = d.how === "place" || Math.abs(dx) + Math.abs(dy) > 0.5;
    const sized = d.px.length !== 4 || (d.px[2] - d.px[0] >= 4 && d.px[3] - d.px[1] >= 4);  // (not a click: a box of 4 px at least)
    if (g && moved && sized) Object.assign(g, toBrief(d.px, p.face, g.kind));
    renderPlan();
    renderBriefOverlay();
  }
  // where a drag puts what it drags, canvas px (d: {how, corner, from, start}; p the pointer): a box moved, a corner
  // pulled or a box drawn from where it went down ([x0, y0, x1, y1], sides sorted), a circle placed ([x, y])
  function dragPx(d, p) {
    const [dx, dy] = [p[0] - d.from[0], p[1] - d.from[1]];
    if (d.how === "move") return d.start.map((v, k) => v + (k % 2 ? dy : dx));
    if (d.how === "place") return p;
    let [x0, y0, x1, y1] = d.how === "draw" ? [d.from[0], d.from[1], p[0], p[1]] : d.start;
    if (d.how === "corner") {
      if (d.corner.includes("w")) x0 = p[0]; else x1 = p[0];
      if (d.corner.includes("n")) y0 = p[1]; else y1 = p[1];
    }
    return [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
  }
  // a pointer on the preview while 「사용자 설정」 is on and no card is open, as briefPointer on an effect's box: down on
  // the box moves it, on a corner pulls it, on an empty place draws it anew; the chips the box covers follow it as it
  // is dragged. Let go, it is kept from the nearest anchor in r (toBrief); a click that drew nothing leaves it as it was
  function areaPointer(what, p, hit) {
    const f = createAreaOn && createBoxesShown ? createAreaFace?.face : null;  // (박스 표시 off: nothing to drag)
    if (!f) return;
    if (what === "down") {
      const start = areaPx();
      areaDrag = start && (hit?.act === "move" || hit?.act === "corner")
        ? { how: hit.act, corner: hit.corner, from: p, start, px: null } : { how: "draw", corner: null, from: p, start: null, px: null };
      return;
    }
    const d = areaDrag;
    if (!d) return;
    d.px = dragPx(d, p);
    if (what === "up") {
      areaDrag = null;
      // (cut to the preview first: a side dragged past it would otherwise be cut at REACH in r, and a box past it
      // altogether would have no width, which the server refuses)
      const [w, h] = f.canvas, cut = (v, hi) => Math.min(Math.max(v, 0), hi);
      const px = [cut(d.px[0], w), cut(d.px[1], h), cut(d.px[2], w), cut(d.px[3], h)];
      const moved = Math.abs(p[0] - d.from[0]) + Math.abs(p[1] - d.from[1]) > 0.5;
      const sized = px[2] - px[0] >= 4 && px[3] - px[1] >= 4;  // (not a click: a box of 4 px at least)
      const kept = moved && sized ? toBrief(px, f, "effect") : null;
      if (kept && kept.box[0] < kept.box[2] && kept.box[1] < kept.box[3]) createAreaBox = kept;
      areaSay();
    }
    renderBriefOverlay();
    renderCreateScope();
  }
  (() => {
    const box = $("brief-overlay");
    // the face the overlay is drawn on: the card's while it is open and holds the preview, else the area's
    const face = () => (createPlan ? (planHoldsPreview() ? createPlan.face : null)
      : createAreaOn && createBoxesShown && mode === "create" ? createAreaFace?.face : null);
    const point = (e, f) => {
      const r = box.getBoundingClientRect(), [w, h] = f.canvas;
      return [(e.clientX - r.left) * w / r.width, (e.clientY - r.top) * h / r.height];
    };
    box.onpointerdown = (e) => {
      const f = face();
      if (!f || e.button !== 0) return;
      e.preventDefault();
      box.setPointerCapture?.(e.pointerId);
      const t = e.target.closest?.("[data-act]"), hit = t ? { ...t.dataset } : null;
      if (createPlan) briefPointer("down", point(e, f), hit);
      else areaPointer("down", point(e, f), hit);
    };
    const on = (what) => (e) => {
      const f = face();
      if (!f) return;
      if (createPlan) { if (briefDrag) briefPointer(what, point(e, f), null); }
      else if (areaDrag) areaPointer(what, point(e, f), null);
    };
    box.onpointermove = on("move");
    box.onpointerup = box.onpointercancel = on("up");
  })();
