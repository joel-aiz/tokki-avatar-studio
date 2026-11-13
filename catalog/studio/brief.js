// Avatar Studio (모션 만들기's brief, 지시서: the card the designer corrects before a make, and the new graphics' places
// and areas drawn on the preview). One of the studio's scripts, loaded after create.js: it uses what that declares
// (createJob, makeMotion, askBrief, showCreateDraft, PART_NAMES, ANCHOR_NAMES, the area of 「사용자 설정」…), and create.js
// calls openBrief, closeBrief, renderBrief, renderBriefOverlay (which draws that area too when no card is open), toBrief,
// fromBrief and briefFace.
"use strict";

  // 지시서 만들기 asks the AI for the brief of the request (api/motion-brief, a job on the make's queue). The card opens
  // in the left column under the request: every field starts as the AI filled it, a field the designer changed is
  // marked (class "changed"). Meanwhile the preview stands at rest and the graphics new in this brief are drawn over it
  // (an effect's area as a dashed box, a mark as a circle of its size), to drag; what is drawn is kept from the nearest
  // anchor in r (toBrief), so it hangs on another face in the same proportion. 이대로 만들기 sends the brief as it is.
  // The brief job's result as the card holds it, or null (no card): {brief (as the designer leaves it), ai (as the AI
  // filled it: what the card marks changes against), face ({canvas, r, anchors (px), sizes (r)} of the avatar shown, or
  // null), fresh (the names of the graphics new in this brief: only these are drawn on the preview), fixes, usage, mode,
  // asked ({request, base, style, continuing}: a make of it goes with them), picked (the graphic chosen on the card: its
  // box or circle lit, and an empty place dragged draws its area)}
  let createBrief = null;
  let briefDrag = null;  // a drag on the preview: {i, how: "move"|"corner"|"draw"|"place", corner, from, start, px} (canvas px)

  const BRIEF_FPS = 30;                       // (the motions' frame rate)
  const BRIEF_LENGTHS = [30, 60, 90, 120];    // 1~4초 (motion_edit.FRAMES: 30~120 from scratch)
  const BRIEF_FRAMES = [30, 120];
  const BRIEF_SLACK = 6, BRIEF_EDGE = 2;      // (motion_brief.TIMING_SLACK: a part's bar off by more is warned of; EDGE)
  // a bar's stretch as the card says it: seconds, and the frames (as ←/→ moves them) under them
  const briefSecs = (s) => `${(s.from / BRIEF_FPS).toFixed(2)}–${(s.to / BRIEF_FPS).toFixed(2)}초`;
  const briefSpanText = (s) => `${briefSecs(s)} (${s.from}–${s.to}프레임)`;
  const briefSpanCell = (s) => `${briefSecs(s)}<small>${s.from}–${s.to}프레임</small>`;
  const BRIEF_NAME = /^[a-z][a-z0-9]{0,15}$/; // (motion_graphics.NAME)
  const BRIEF_MAX_GRAPHICS = 4, BRIEF_MAX_PIECES = 8, BRIEF_MAX_WHAT = 60;  // (motion_graphics, motion_brief.MAX_WHAT)
  const BRIEF_COORD = 8, BRIEF_REACH = 20;    // |at|, |box| in r (motion_graphics.COORD; motion_brief.REACH)
  // a mark's sizes in r (motion_brief.size_target, the reference face's): the face's own are used, these only when the
  // server could not give the face
  const BRIEF_SIZES = new Map([["half", 1.732], ["mark", 3.464], ["double", 6.928], ["head", 13.252]]);
  const BRIEF_KINDS = new Map([["mark", "기호"], ["effect", "효과"]]);
  const BRIEF_SIZE_NAMES = new Map([["half", "기호의 ½"], ["mark", "기호만큼"], ["double", "기호의 2배"], ["head", "머리만큼"]]);
  const BRIEF_OWN = ["own", "원래 크기"];  // (motion_brief.OWN: a mark as it is drawn, not resized; it has no size in r)
  const BRIEF_MOVES = new Map([["rise", "솟아오름"], ["fall", "떨어짐"], ["stay", "제자리"], ["spread", "퍼짐"], ["shake", "흔들림"]]);

  const briefClone = (x) => JSON.parse(JSON.stringify(x));
  const briefSize = (size, face) => {
    const own = face?.sizes && Object.hasOwn(face.sizes, size) ? Number(face.sizes[size]) : NaN;
    return Number.isFinite(own) ? own : BRIEF_SIZES.get(size) || BRIEF_SIZES.get("mark");
  };
  const briefAnchor = (face, a) => (face?.anchors && ANCHOR_NAMES.has(a) && Object.hasOwn(face.anchors, a) ? face.anchors[a] : null);

  // ---- the places: canvas px <-> the brief's (an anchor, and r from it; y down)
  // a box drawn ([x0, y0, x1, y1] canvas px: an effect's area) or a circle's centre ([x, y]: a mark's place) as the
  // brief keeps it: the anchor nearest its centre, and the box ({anchor, box}) or the place ({anchor, at}) in r from it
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
  // a graphic of the brief in canvas px: an effect's box [x0, y0, x1, y1], a mark's centre [x, y]; null without its anchor
  function fromBrief(g, face) {
    const a = briefAnchor(face, g.anchor);
    if (!a) return null;
    const [ax, ay] = a, r = face.r;
    if (g.kind === "effect") return [ax + g.box[0] * r, ay + g.box[1] * r, ax + g.box[2] * r, ay + g.box[3] * r];
    return [ax + g.at[0] * r, ay + g.at[1] * r];
  }
  // what the preview draws: the graphics new in the brief ({i, name, kind, px, radius (a mark's circle, px)}), the
  // effects' boxes first and the marks' circles over them (so a circle in a box can still be taken). own: {name: its
  // size in r, corner to corner} of a graphic drawn as it is (size "own": the mark brought in), its circle that big
  function overlayItems(brief, face, fresh, own = new Map()) {
    if (!face) return [];
    const across = (g) => (g.size === "own" && own.has(g.name) ? own.get(g.name) : briefSize(g.size, face));
    const items = brief.graphics.map((g, i) => ({ i, name: g.name, kind: g.kind, px: fromBrief(g, face),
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
  // middle there, at the brief's size name (null: its own): corner to corner, "head" across x (motion_brief._mark_size)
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
  // the mark a card's brief was asked with ({label, name, anchor, shapes}), null with none
  const briefMark = (b) => (b?.asked?.mark && createMarks?.get(b.asked.mark)) || null;
  // {name: size in r} of the mark a card's brief brings in, for its circle while it is drawn as it is (overlayItems)
  function briefOwnSizes(b) {
    const m = briefMark(b), e = m ? markExtent(m.shapes) : null;
    return new Map(e ? [[m.name, Math.hypot(e[2] - e[0], e[3] - e[1])]] : []);
  }
  // the place fields a graphic starts with as a kind (motion_brief.default_graphic: the marks' spot at a mark's size; an
  // effect, the square of twice a mark around it)
  function briefKindStart(kind, face) {
    const half = briefSize("double", face) / 2;
    return { kind, anchor: "spot", at: [0, 0], box: kind === "effect" ? [-half, -half, half, half] : [0, 0, 0, 0], size: "mark" };
  }
  const briefFace = (f) => (f && Array.isArray(f.canvas) && f.canvas.length === 2 && f.canvas.every((v) => v > 0) &&
    Number(f.r) > 0 && f.anchors && typeof f.anchors === "object" &&
    [...ANCHOR_NAMES.keys()].some((a) => Array.isArray(briefAnchor(f, a))) ? f : null);  // (an anchor at least, for toBrief)

  // ---- the card
  function openBrief(result, asked) {
    const fresh = (Array.isArray(result.fresh) ? result.fresh : []).filter((n) => typeof n === "string");
    createBrief = { brief: briefClone(result.brief), ai: briefClone(result.brief), face: briefFace(result.face), fresh,
                    fixes: Array.isArray(result.fixes) ? result.fixes : [], usage: result.usage || null, mode: result.mode,
                    asked, picked: result.brief.graphics.find((g) => fresh.includes(g.name))?.name ?? null,
                    own: result.own ?? null };  // (the v of the draft whose own brief this is, opened by 이어서 고치기)
    briefAlignBars(createBrief.brief);
    briefDrag = null;
    renderBrief();
    if (mode === "create") showCreateDraft();
  }
  function closeBrief() {
    if (!createBrief) return;
    createBrief = null;
    briefDrag = null;
    renderBrief();
    if (mode === "create") showCreateDraft();
  }
  function renderBrief() {
    const card = $("create-brief"), b = createBrief;
    card.hidden = !b;
    card.innerHTML = b ? briefCardHtml(b.brief, b.face, b.ai, { base: b.asked.base, continuing: !!b.asked.continuing,
      fresh: b.fresh, picked: b.picked, imported: briefMark(b)?.name ?? null,
      busy: !!createJob || !!createBlocked(), fixes: b.fixes, usage: b.usage, mode: b.mode }) : "";
    if (b) renderCreateForm();  // (the card's 바로 만들기 and 다시 해석 stopped while nothing is chosen in 고칠 범위)
  }
  function briefStatus() {
    const b = createBrief;
    if (b.own) return `v${b.own}의 지시서를 고치는 중 · 새 그림은 이 시안에 있던 것이라 프리뷰에서 고치지 않습니다(카드나 요청 글로 고칩니다).`;
    if (!b.face) return "지시서를 고치는 중 · 이 아바타의 기준점을 받지 못해 새 그림의 자리·영역은 카드에서만 고칩니다.";
    if (!overlayItems(b.brief, b.face, b.fresh).length) return "지시서를 고치는 중 · 프리뷰는 쉬는 자세입니다.";
    return "지시서를 고치는 중 · 새 그림의 점선 상자와 원을 끌어 자리·영역을 정합니다. 카드에서 효과를 고른 채 빈 곳을 끌면 새로 그립니다.";
  }

  // the card's HTML: the parts, the length, each graphic (kind, place or area, size, move, count), the timing bars and
  // the buttons. A field other than the AI's (aiBrief) is marked "changed"; a graphic the AI did not give, as a whole.
  // The AI's words (names, descriptions, the note) only ever go through esc
  // imported: the name of the graphic of the mark brought in (기호 under the base), which has 「원래 크기」 among its sizes
  function briefCardHtml(brief, face, ai, { base = null, continuing = false, fresh = [], picked = null, busy = false, fixes = [],
                                            usage = null, mode: how = "", imported = null } = {}) {
    const row = (changed, cls, inner, extra = "") => `<div class="${changed ? "changed " : ""}${cls}"${extra}>${inner}</div>`;
    const chip = (act, data, on, text, { title = "", disabled = false } = {}) =>
      `<button type="button" class="brief-chip" data-act="${act}" ${data} aria-pressed="${on}"` +
      `${title ? ` title="${esc(title)}"` : ""}${disabled ? " disabled" : ""}>${esc(text)}</button>`;
    const key = (text) => `<span class="brief-key">${text}</span>`;
    const frames = brief.frames, secs = (f) => `${Number((f / BRIEF_FPS).toFixed(1))}초`;
    const num = (v) => String(Math.round(v * 100) / 100);
    const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
    const samePlace = (g, w) => g.kind === w.kind && g.anchor === w.anchor &&
      JSON.stringify(g.kind === "effect" ? g.box : g.at) === JSON.stringify(w.kind === "effect" ? w.box : w.at);
    const out = [];
    out.push(`<div class="brief-head"><b>지시서</b><span class="brief-hint">AI가 채운 값에서 시작합니다. 바꾼 칸은 표시됩니다</span>` +
      `<button type="button" class="link" data-act="close" title="지시서를 닫습니다(만들지 않습니다)">닫기</button></div>`);
    if (brief.note) out.push(`<div class="brief-note">${esc(brief.note)}</div>`);
    // 고칠 부위
    // (the parts not chosen keep to what the make is compared with: the draft gone on from, else the base, else rest)
    const extra = brief.parts.filter((p) => !PART_NAMES.has(p));
    const kept = continuing ? "이전 시안" : base ? "베이스" : "쉬는 자세";
    out.push(row(!sameSet(brief.parts, ai.parts), "brief-row", key("고칠 부위") +
      `<div class="brief-chips">${[...PART_IDS, ...extra].map((p) =>
        chip("part", `data-part="${esc(p)}"`, brief.parts.includes(p), partLabel(p))).join("")}</div>` +
      `<span class="brief-hint">${brief.parts.length ? `나머지는 ${kept} 그대로 두고 자연스럽게 이어집니다` : "고르지 않으면 모션 전체를 고칩니다"}</span>`));
    // 길이 (a base keeps its own)
    const locked = !!base;
    out.push(row(frames !== ai.frames, "brief-row", key("길이") + `<div class="brief-chips">${BRIEF_LENGTHS.map((f) =>
      chip("frames", `data-frames="${f}"`, f === frames, secs(f), { title: `${f}프레임`, disabled: locked })).join("")}` +
      `<label class="brief-num">직접 <input type="number" data-act="frames-n" min="${BRIEF_FRAMES[0]}" max="${BRIEF_FRAMES[1]}" ` +
      `step="1" value="${frames}"${locked ? " disabled" : ""}> 프레임</label></div>` +
      (locked ? `<span class="brief-hint">베이스 길이 ${frames}프레임(${secs(frames)})으로 정해져 있습니다</span>` : "")));
    // 새 그림
    brief.graphics.forEach((g, i) => {
      const was = ai.graphics.find((w) => w.name === g.name), fresh1 = fresh.includes(g.name);
      const changed = (differs) => !!was && differs(was);  // (a graphic the AI did not give is marked as a whole)
      const anchor = esc(ANCHOR_NAMES.get(g.anchor) || g.anchor);
      const where = !fresh1 ? "베이스나 이전 시안에 있던 그림이라 프리뷰에서 고치지 않습니다(요청 글로 고칩니다)"
        : !face ? "이 아바타의 기준점을 받지 못해 프리뷰에서 고칠 수 없습니다"
        : g.kind === "effect" ? "프리뷰의 점선 상자를 끌어 옮기고 모서리로 크기를 바꿉니다. 고른 채 빈 곳을 끌면 새로 그립니다"
        : "프리뷰의 원을 끌어 옮깁니다";
      const inner = [];
      inner.push(`<div class="brief-row">${key(`새 그림 ${i + 1}`)}<b class="brief-gname">「${esc(g.name)}」</b>` +
        `<span class="brief-what">${esc(g.what)}</span></div>`);
      inner.push(row(changed((w) => g.kind !== w.kind), "brief-row", key("종류") + `<div class="brief-chips">${[...BRIEF_KINDS].map(([k, text]) =>
        chip("kind", `data-g="${i}" data-kind="${k}"`, g.kind === k, text)).join("")}</div>`));
      if (g.kind === "effect") {
        const [x0, y0, x1, y1] = g.box;
        inner.push(row(changed((w) => !samePlace(g, w)), "brief-row", key("영역") +
          `<span>${anchor} 기준 ${num(x1 - x0)}×${num(y1 - y0)}r 상자 (효과가 보이는 전체 범위)</span><span class="brief-hint">${where}</span>`));
      } else {
        const off = g.at[0] || g.at[1] ? `에서 (${num(g.at[0])}, ${num(g.at[1])})r` : "";
        inner.push(row(changed((w) => !samePlace(g, w)), "brief-row", key("자리") + `<span>${anchor}${off}</span><span class="brief-hint">${where}</span>`));
        // (「원래 크기」: the mark brought in as it is drawn, not resized; the other graphics have no drawing of their own yet)
        const own = g.name === imported || g.size === BRIEF_OWN[0];
        inner.push(row(changed((w) => g.size !== w.size), "brief-row", key("크기") + `<div class="brief-chips">${
          (own ? [BRIEF_OWN] : []).concat([...BRIEF_SIZE_NAMES]).map(([s, text]) =>
            chip("size", `data-g="${i}" data-size="${s}"`, g.size === s, text,
                 s === BRIEF_OWN[0] ? { title: "가져온 기호의 그려진 크기 그대로" } : {})).join("")}</div>`));
      }
      inner.push(row(changed((w) => g.move !== w.move), "brief-row", key("움직임") + `<div class="brief-chips">${[...BRIEF_MOVES].map(([m, text]) =>
        chip("move", `data-g="${i}" data-move="${m}"`, g.move === m, text)).join("")}</div>`));
      inner.push(row(changed((w) => g.count !== w.count), "brief-row", key("개수") +
        `<input type="number" data-act="count" data-g="${i}" min="1" max="${BRIEF_MAX_PIECES}" step="1" value="${g.count}">`));
      inner.push(`<div class="brief-acts">` +
        (fresh1 && face ? `<button type="button" data-act="pick" data-g="${i}" aria-pressed="${picked === g.name}" ` +
          `title="프리뷰에서 이 그림의 상자·원을 강조합니다">${picked === g.name ? "프리뷰에서 고르는 중" : "프리뷰에서 고르기"}</button>` : "") +
        `<button type="button" data-act="remove" data-g="${i}">이 그림 빼기</button></div>`);
      out.push(row(!was, `brief-graphic${picked === g.name ? " picked" : ""}`, inner.join(""), ` data-g="${i}"`));
    });
    out.push(`<div class="brief-acts"><button type="button" data-act="add"${brief.graphics.length >= BRIEF_MAX_GRAPHICS ? " disabled" : ""} ` +
      `title="새 그림을 직접 더합니다(이름·설명을 묻고, 기호 자리에 기호만큼의 크기로 시작합니다)">+ 새 그림</button></div>`);
    // 타이밍, in two groups that say what a bar is and what moving it does: a part's bar is when that part moves (the AI
    // is told; the made motion is only warned of when off by more than BRIEF_SLACK frames), a graphic's when it shows
    // (held to it by the server: hidden outside, BRIEF_EDGE frames to come in and go out). A bar of the timeline on a
    // graphic is not drawn: the graphic's own bar is the one (briefAlignBars keeps the two the same)
    const partBars = brief.timeline.map((t, j) => ({ t, j })).filter(({ t }) => !String(t.target).startsWith("graphic:"))
      .map(({ t, j }) => {
        const was = ai.timeline.find((w) => w.target === t.target), label = partLabel(String(t.target));
        return { key: `t${j}`, label, s: t, changed: !was || was.from !== t.from || was.to !== t.to,
                 title: `${label}: 쉬는 자세를 떠났다가 돌아오는 때. AI에게 이 때 움직이라고 전합니다` };
      });
    const graphicBars = brief.graphics.map((g, i) => {
      const was = ai.graphics.find((w) => w.name === g.name);
      return { key: `g${i}`, label: `새 그림 ${i + 1}`, s: g, changed: !!was && (was.from !== g.from || was.to !== g.to),
               title: `「${g.name}」 ${g.what}: 이 구간에만 보이고 밖에서는 숨습니다` };
    });
    if (partBars.length || graphicBars.length) {
      const pct = (v) => (v / frames * 100).toFixed(2);
      const end = (b, which) => `<span class="brief-end ${which}" tabindex="0" role="slider" data-act="end" data-bar="${b.key}" ` +
        `data-end="${which}" aria-label="${esc(b.label)} ${which === "from" ? "시작" : "끝"} 프레임" aria-valuemin="0" ` +
        `aria-valuemax="${frames}" aria-valuenow="${b.s[which]}" aria-valuetext="${briefSpanText(b.s)}"></span>`;
      const line = (b) => row(b.changed, "brief-line", `<span class="brief-line-label">${esc(b.label)}</span>` +
        `<div class="brief-track" data-bar="${b.key}"><div class="brief-bar" style="left:${pct(b.s.from)}%;width:${pct(b.s.to - b.s.from)}%">` +
        `${end(b, "from")}${end(b, "to")}</div></div><span class="brief-frames">${briefSpanCell(b.s)}</span>`, ` title="${esc(b.title)}"`);
      // the seconds over the tracks: each whole one, and the end (a whole one too near the end left out)
      const ticks = [];
      for (let f = 0; f < frames - BRIEF_FPS / 2; f += BRIEF_FPS) ticks.push(f);
      ticks.push(frames);
      out.push(`<div class="brief-row brief-timing">${key("타이밍")}<span class="brief-hint">막대는 그 일이 일어나는 때입니다. ` +
        `양 끝을 끌어 바꿉니다(끝을 누르고 ←/→로 1프레임씩, 30프레임 = 1초)</span></div>`);
      out.push(`<div class="brief-line brief-scale-line"><span></span><div class="brief-scale">${ticks.map((f) =>
        `<span style="left:${pct(f)}%">${secs(f)}</span>`).join("")}</div><span></span></div>`);
      if (partBars.length) {
        out.push(`<div class="brief-timing-sub"><b>부위가 움직이는 때</b><span class="brief-hint">AI에게 전하는 목표입니다. ` +
          `만든 모션이 ${BRIEF_SLACK}프레임 넘게 어긋나면 고치지 않고 경고만 합니다</span></div>`);
        partBars.forEach((b) => out.push(line(b)));
      }
      if (graphicBars.length) {
        out.push(`<div class="brief-timing-sub"><b>새 그림이 보이는 때</b><span class="brief-hint">이 구간 밖에서는 그림을 숨깁니다. ` +
          `만든 뒤 서버가 그대로 맞춥니다(들어오고 나가는 ${BRIEF_EDGE}프레임은 둠)</span></div>`);
        graphicBars.forEach((b) => out.push(line(b)));
      }
    }
    if (fixes.length) {
      out.push(`<div class="create-sub"><b>고친 곳 ${fixes.length}</b><ul>${fixes.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`);
    }
    if (usage) out.push(`<div class="create-usage">지시서: ${esc(usageText(usage, how))}</div>`);
    const off = busy ? " disabled" : "";
    out.push(`<div class="brief-buttons"><button type="button" data-act="reask"${off} title="요청 글을 고친 뒤 지시서를 새로 받습니다">다시 해석</button>` +
      `<button type="button" data-act="direct"${off} title="지시서를 쓰지 않고 왼쪽의 요청으로 바로 만듭니다">지시서 없이 바로 만들기</button>` +
      `<button type="button" class="primary" data-act="make"${off} title="이 지시서와 요청 글·이미지로 모션을 만듭니다">이대로 만들기</button></div>`);
    return out.join("");
  }

  // ---- what the card's buttons and fields do (d: the element's dataset; el: the element, for an input's value)
  const briefInt = (v, lo, hi, was) => {
    const n = Math.round(Number(v));
    return Number.isFinite(n) ? Math.min(Math.max(n, lo), hi) : was;
  };
  // a stretch of the timing ("g<i>": a graphic's, "t<j>": a bar of the timeline)
  function briefStretch(b, bar) {
    const i = Number(String(bar).slice(1));
    return (bar[0] === "g" ? b.brief.graphics[i] : bar[0] === "t" ? b.brief.timeline[i] : null) || null;
  }
  function setStretchEnd(s, end, f, frames) {
    if (end === "from") s.from = Math.min(Math.max(Math.round(f), 0), s.to - 1);
    else s.to = Math.max(Math.min(Math.round(f), frames), s.from + 1);
  }
  // a bar of the timeline on a graphic ("graphic:<name>", the AI may give one) is that graphic's own stretch, which the
  // server holds the graphic to: kept the same, so the AI is not told two times for one graphic
  function briefAlignBars(brief) {
    for (const t of brief.timeline) {
      const g = String(t.target).startsWith("graphic:") && brief.graphics.find((x) => `graphic:${x.name}` === t.target);
      if (g) { t.from = g.from; t.to = g.to; }
    }
  }
  function setBriefFrames(b, frames) {
    b.brief.frames = frames;
    for (const s of [...b.brief.graphics, ...b.brief.timeline]) {
      s.to = Math.min(s.to, frames);
      s.from = Math.min(s.from, s.to - 1);
    }
  }
  async function briefAct(d, el = null) {
    const b = createBrief;
    if (!b) return false;
    const g = d.g !== undefined ? b.brief.graphics[Number(d.g)] : null;
    switch (d.act) {
      case "part": {
        if (typeof d.part !== "string") return false;
        const parts = b.brief.parts;
        b.brief.parts = parts.includes(d.part) ? parts.filter((p) => p !== d.part)
          : [...PART_IDS, ...parts.filter((p) => !PART_NAMES.has(p))].filter((p) => p === d.part || parts.includes(p));
        break;
      }
      case "frames": if (!b.asked.base && BRIEF_LENGTHS.includes(Number(d.frames))) setBriefFrames(b, Number(d.frames)); break;
      case "frames-n": if (!b.asked.base) setBriefFrames(b, briefInt(el?.value, BRIEF_FRAMES[0], BRIEF_FRAMES[1], b.brief.frames)); break;
      case "kind": if (g && BRIEF_KINDS.has(d.kind) && g.kind !== d.kind) Object.assign(g, briefKindStart(d.kind, b.face)); break;
      case "size": if (g && (BRIEF_SIZE_NAMES.has(d.size) || d.size === BRIEF_OWN[0])) g.size = d.size; break;
      case "move": if (g && BRIEF_MOVES.has(d.move)) g.move = d.move; break;
      case "count": if (g) g.count = briefInt(el?.value, 1, BRIEF_MAX_PIECES, g.count); break;
      case "pick": if (g) b.picked = b.picked === g.name ? null : g.name; break;
      case "remove": if (g) removeBriefGraphic(b, Number(d.g)); break;
      case "add": return addBriefGraphic();
      case "reask": return askBrief(b.asked.request);
      case "direct": return makeMotion();
      case "make": return makeMotion({ brief: b.brief });
      case "close": closeBrief(); return true;
      default: return false;
    }
    renderBrief();
    renderBriefOverlay();
    return true;
  }
  // a key on a timing bar's end: ←/→ moves it a frame (the end keeps the focus through the card drawn again)
  function briefKey(d, key) {
    const b = createBrief;
    if (!b || d.act !== "end" || (key !== "ArrowLeft" && key !== "ArrowRight")) return false;
    const s = briefStretch(b, d.bar);
    if (!s || (d.end !== "from" && d.end !== "to")) return false;
    setStretchEnd(s, d.end, s[d.end] + (key === "ArrowRight" ? 1 : -1), b.brief.frames);
    briefAlignBars(b.brief);
    renderBrief();
    $("create-brief").querySelector(`.brief-end[data-bar="${d.bar}"][data-end="${d.end}"]`)?.focus();
    return true;
  }
  function removeBriefGraphic(b, i) {
    const [g] = b.brief.graphics.splice(i, 1);
    if (!g) return;
    b.brief.timeline = b.brief.timeline.filter((t) => t.target !== `graphic:${g.name}`);
    b.brief.parts = b.brief.parts.filter((p) => p !== `graphic:${g.name}`);
    b.fresh = b.fresh.filter((n) => n !== g.name);
    if (b.picked === g.name) b.picked = null;
  }
  // + 새 그림: a name (as the server takes it, and not one the brief has) and a line of what it is asked, then the
  // graphic as motion_brief.default_graphic starts it (a mark at the marks' spot, a mark's size, in place, one, all
  // through), new on the preview and picked. With parts chosen, 새 그림 is one of them
  async function addBriefGraphic() {
    const b = createBrief;
    if (!b || b.brief.graphics.length >= BRIEF_MAX_GRAPHICS) return false;
    let name = "";
    for (;;) {
      const got = await askText("새 그림 이름 (영문 소문자로 시작, 영문 소문자·숫자 16자까지. 예: flame)", name);
      if (got === null) return false;
      name = got.trim();
      if (!BRIEF_NAME.test(name)) { toast("그림 이름은 영문 소문자로 시작하고 영문 소문자·숫자 16자까지 적어 주세요"); continue; }
      if (b.brief.graphics.some((g) => g.name === name)) { toast(`'${name}': 이미 있는 그림 이름입니다`); continue; }
      break;
    }
    const what = await askText("이 그림의 한 줄 설명 (예: 솟아오르는 불꽃)", "");
    if (what === null || createBrief !== b) return false;  // (cancelled, or the card closed or asked anew meanwhile)
    b.brief.graphics.push({ name, what: what.trim().slice(0, BRIEF_MAX_WHAT), ...briefKindStart("mark", b.face),
                            move: "stay", count: 1, from: 0, to: b.brief.frames });
    b.fresh.push(name);
    b.picked = name;
    if (b.brief.parts.length && !b.brief.parts.includes("graphic")) b.brief.parts.push("graphic");
    renderBrief();
    renderBriefOverlay();
    return true;
  }
  (() => {
    const card = $("create-brief");
    card.onclick = (e) => { const t = e.target.closest?.("button[data-act]"); if (t && !t.disabled) briefAct(t.dataset, t); };
    card.onchange = (e) => { const t = e.target; if (t.matches?.("input[data-act]")) briefAct(t.dataset, t); };
    card.onkeydown = (e) => { if (e.target.dataset?.act === "end" && briefKey(e.target.dataset, e.key)) e.preventDefault(); };
    // a timing bar's end dragged along its track (the bar follows; the card is drawn again when it is let go)
    let drag = null;
    card.onpointerdown = (e) => {
      const t = e.target.closest?.(".brief-end"), track = t?.closest(".brief-track");
      const s = t && track && createBrief ? briefStretch(createBrief, t.dataset.bar) : null;
      if (!s || e.button !== 0) return;
      e.preventDefault();
      card.setPointerCapture?.(e.pointerId);
      t.focus();
      drag = { rect: track.getBoundingClientRect(), s, end: t.dataset.end, bar: t.dataset.bar, track };
    };
    card.onpointermove = (e) => {
      if (!drag || !createBrief) return;
      const frames = createBrief.brief.frames, s = drag.s;
      setStretchEnd(s, drag.end, (e.clientX - drag.rect.left) / drag.rect.width * frames, frames);
      const bar = drag.track.querySelector(".brief-bar");
      bar.style.left = (s.from / frames * 100).toFixed(2) + "%";
      bar.style.width = ((s.to - s.from) / frames * 100).toFixed(2) + "%";
      const label = drag.track.parentElement.querySelector(".brief-frames");
      if (label) label.innerHTML = briefSpanCell(s);  // (numbers only)
      briefAlignBars(createBrief.brief);
    };
    card.onpointerup = card.onpointercancel = () => {
      if (!drag) return;
      const { bar, end } = drag;
      drag = null;
      renderBrief();
      card.querySelector(`.brief-end[data-bar="${bar}"][data-end="${end}"]`)?.focus();
    };
  })();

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
    const box = $("brief-overlay"), b = createBrief;
    if (!b) { renderAreaOverlay(box); return; }
    box.hidden = !b.face || mode !== "create";
    box.classList.toggle("view", false);
    if (box.hidden) { box.innerHTML = ""; return; }
    const [w, h] = b.face.canvas, n = overlayNum, m = briefMark(b);
    const items = overlayItems(b.brief, b.face, b.fresh, briefOwnSizes(b)).map((it) => {
      const px = briefDrag?.i === it.i && briefDrag.px ? briefDrag.px : it.px;
      const lit = b.picked === it.name ? " picked" : "";
      const g = b.brief.graphics[it.i];
      const drawn = m && it.name === m.name ? markSvg(m, it.kind === "effect" ? markAt(m, b.face, { box: px })
        : markAt(m, b.face, { centre: px, size: g.size === BRIEF_OWN[0] ? null : g.size })) : "";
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
  // with a mark picked, puts it there. Let go, what was dragged is kept as the brief keeps it (toBrief); a click that
  // moved nothing leaves the graphic as it was
  function briefPointer(what, p, hit) {
    const b = createBrief;
    if (!b?.face) return;
    if (what === "down") {
      const i = hit ? Number(hit.g) : -1, g = b.brief.graphics[i];
      if (g && b.fresh.includes(g.name) && (hit.act === "move" || hit.act === "corner")) {
        b.picked = g.name;
        briefDrag = { i, how: hit.act, corner: hit.corner, from: p, start: fromBrief(g, b.face), px: null };
      } else {
        const pi = b.brief.graphics.findIndex((x) => x.name === b.picked && b.fresh.includes(x.name));
        if (pi >= 0) briefDrag = { i: pi, how: b.brief.graphics[pi].kind === "effect" ? "draw" : "place", from: p, start: null, px: null };
      }
      if (briefDrag?.how === "place") briefDrag.px = p;
      renderBrief();
      renderBriefOverlay();
      return;
    }
    const d = briefDrag;
    if (!d) return;
    const [dx, dy] = [p[0] - d.from[0], p[1] - d.from[1]];
    d.px = dragPx(d, p);
    if (what !== "up") { renderBriefOverlay(); return; }
    briefDrag = null;
    const g = b.brief.graphics[d.i];
    const moved = d.how === "place" || Math.abs(dx) + Math.abs(dy) > 0.5;
    const sized = d.px.length !== 4 || (d.px[2] - d.px[0] >= 4 && d.px[3] - d.px[1] >= 4);  // (not a click: a box of 4 px at least)
    if (g && moved && sized) Object.assign(g, toBrief(d.px, b.face, g.kind));
    renderBrief();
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
    // the face the overlay is drawn on: the card's while it is open, else the area's
    const face = () => (createBrief ? createBrief.face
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
      if (createBrief) briefPointer("down", point(e, f), hit);
      else areaPointer("down", point(e, f), hit);
    };
    const on = (what) => (e) => {
      const f = face();
      if (!f) return;
      if (createBrief) { if (briefDrag) briefPointer(what, point(e, f), null); }
      else if (areaDrag) areaPointer(what, point(e, f), null);
    };
    box.onpointermove = on("move");
    box.onpointerup = box.onpointercancel = on("up");
  })();
