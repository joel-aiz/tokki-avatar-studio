// Avatar Studio (모션 만들기's brief, 지시서: the card the designer corrects before a make, and the new graphics' places
// and areas drawn on the preview). One of the studio's scripts, loaded after create.js: it uses what that declares
// (createJob, makeMotion, askBrief, showCreateDraft, createChoices, PART_NAMES, ANCHOR_NAMES, the area of 「사용자 설정」…),
// and create.js calls openBrief, closeBrief, renderBrief, renderBriefOverlay (which draws that area too when no card is
// open), toBrief, fromBrief, briefFace and briefBlock.
"use strict";

  // 지시서 만들기 asks the AI for the brief of the request (api/motion-brief, a job on the make's queue). The card opens
  // in the left column under the request: every field starts as the AI filled it, a field the designer changed is
  // marked (class "changed"). Meanwhile the preview stands at rest and the graphics new in this brief are drawn over it
  // (an effect's area as a dashed box, a mark as a circle of its size), to drag; what is drawn is kept from the nearest
  // anchor in r (toBrief), so it hangs on another face in the same proportion. 이대로 만들기 sends the brief as it is,
  // unless briefBlock says why not (said over it).
  // The brief job's result as the card holds it, or null (no card): {brief (as the designer leaves it), ai (as the AI
  // filled it: what the card marks changes against), face ({canvas, r, anchors (px), sizes (r)} of the avatar shown, or
  // null), fresh (the names of the graphics new in this brief: only these are drawn on the preview), fixes, usage, mode,
  // asked ({request, base, style, continuing, mark, scope}: a make of it goes with them; the card adds and takes away
  // rows only when the scope was the whole motion), picked (the graphic chosen on the card: its box or circle lit, and
  // an empty place dragged draws its area), ignoreImpossible (「이 항목은 빼고 만들기」), folded (the groups closed)}
  let createBrief = null;
  let briefDrag = null;  // a drag on the preview: {i, how: "move"|"corner"|"draw"|"place", corner, from, start, px} (canvas px)

  const BRIEF_FPS = 30;                       // (the motions' frame rate)
  const BRIEF_LENGTHS = [30, 60, 90, 120];    // 1~4초 (motion_edit.FRAMES: 30~120 from scratch)
  const BRIEF_FRAMES = [30, 120];
  // a step's stretch as the card says it: seconds (the frames under them)
  const briefSecs = (s) => `${(s.from / BRIEF_FPS).toFixed(2)}–${(s.to / BRIEF_FPS).toFixed(2)}초`;
  // the rows of the brief (motion_brief.ROWS and ROW_LABELS: the names when the server gave no choices), the body's and
  // the face's, and those 표정 바탕 goes with (motion_brief.FACE_ROWS)
  const BRIEF_ROWS = new Map([["head", "고개"], ["body", "몸"], ["arm_L", "왼팔"], ["arm_R", "오른팔"], ["eyes", "눈"],
    ["brows", "눈썹"], ["mouth", "입"], ["cheeks", "볼"], ["accents", "곁들임"]]);
  const BRIEF_MOVE_ROWS = ["head", "body", "arm_L", "arm_R"], BRIEF_FACE_ROWS = ["eyes", "brows", "mouth", "cheeks", "accents"];
  const BRIEF_FEELING_ROWS = ["eyes", "brows", "mouth", "cheeks"];
  const BRIEF_ROWS_OF_PARTS = [...BRIEF_MOVE_ROWS, ...BRIEF_FEELING_ROWS];  // (a part each: motion_parts.FIXED)
  const BRIEF_EASES = new Map([["smooth", "부드럽게"], ["snap", "튕기듯"]]);  // (motion_brief.STEP_EASE_LABELS)
  // (motion_brief.MAX_STEPS, MAX_REPEAT, MAX_ACTION, MAX_EXTRA, MAX_STEP_NAME, MAX_DOES)
  const BRIEF_MAX_STEPS = 8, BRIEF_MAX_REPEAT = 8;
  const BRIEF_MAX_ACTION = 80, BRIEF_MAX_EXTRA = 300, BRIEF_MAX_STEP_NAME = 20, BRIEF_MAX_DOES = 80;
  const BRIEF_SHOWN = "보임";  // (motion_brief.SHOWN: a graphic's cell in a step it shows in with no words of its own)
  // what stops 이대로 만들기 (briefBlock)
  const BRIEF_NOTHING = "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요";
  const BRIEF_LEAVE_OUT = "만들 수 없는 항목을 빼고 만들려면 위의 체크를 켜 주세요";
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

  // ---- the rows, the steps and what stops the make
  // a row's chips as the server lists them ({id, label, also}, createChoices), [] when it gave none; a row's name
  const briefChoices = (row) => createChoices?.rows.find((r) => r.id === row)?.choices || [];
  const briefRowName = (row) => createChoices?.rows.find((r) => r.id === row)?.label || BRIEF_ROWS.get(row) || row;
  // a step's words in a target's cell ("" none: no cell, or blanks only), as the server reads them
  const briefCell = (s, target) => {
    const v = s?.does && Object.hasOwn(s.does, target) ? s.does[target] : "";
    return typeof v === "string" && v.trim() ? v : "";
  };
  const briefShown = (brief, g) => brief.steps.some((s) => briefCell(s, `graphic:${g.name}`));
  // each graphic's from/to worked out from the steps as the server does (motion_brief.clean_brief): shown from the first
  // step its cell has words in to the last, a step between with none filled 「보임」. One with no words in any step is
  // left as it is (the server fills every step; the card stops the make: briefBlock). Called whenever a step or a
  // cell changes, so the preview's graphics keep the same stretch
  function briefSpans(brief) {
    for (const g of brief.graphics) {
      const target = `graphic:${g.name}`;
      const on = brief.steps.flatMap((s, i) => (briefCell(s, target) ? [i] : []));
      if (!on.length) continue;
      const [first, last] = [on[0], on[on.length - 1]];
      for (let i = first; i <= last; i++) if (!briefCell(brief.steps[i], target)) brief.steps[i].does[target] = BRIEF_SHOWN;
      g.from = brief.steps[first].from;
      g.to = brief.steps[last].to;
    }
  }
  // whether a card's brief has anything to make (motion_brief.makeable, and the mark picked: the make's own)
  const briefMakeable = (brief, mark) => Object.values(brief.rows).some((chips) => chips.length) ||
    brief.graphics.length > 0 || !!mark;
  // whether 표정 바탕 goes with the brief: a row of the face with a chip (motion_brief._feeling keeps it then only)
  const briefFeels = (brief) => BRIEF_FEELING_ROWS.some((r) => brief.rows[r]?.length > 0);
  // the brief as a make sends it: no cells of a row with no chip, no feeling with no face row with a chip (the server
  // leaves both out, motion_brief.clean_brief, and would say so each make). The card keeps its own: a chip turned on
  // again finds its cells and 표정 바탕 as they were
  function briefSent(brief) {
    const out = JSON.parse(JSON.stringify(brief));
    const idle = Object.keys(out.rows).filter((r) => !out.rows[r].length);
    for (const s of out.steps) for (const r of idle) delete s.does[r];
    if (!briefFeels(out)) out.feeling = null;
    return out;
  }
  // why 이대로 만들기 cannot go ("" it can), b a card (createBrief): nothing to make, then a graphic shown in no step, then
  // asks it cannot make the designer has not left out
  function briefBlock(b) {
    const brief = b.brief;
    if (!briefMakeable(brief, b.asked?.mark)) return BRIEF_NOTHING;
    const unseen = brief.graphics.find((g) => !briefShown(brief, g));
    if (unseen) return `새 그림 ${unseen.name}: 보이는 단계가 없습니다`;
    if (brief.impossible.length && !b.ignoreImpossible) return BRIEF_LEAVE_OUT;
    return "";
  }
  // whether a text field of the card differs from the AI's ("action", "extra", "name|<step>", "cell|<step>|<target>")
  function briefDiffers(brief, ai, field) {
    const [what, i, target] = field.split("|");
    if (what === "action" || what === "extra") return brief[what] !== ai[what];
    const s = brief.steps[Number(i)], w = ai.steps[Number(i)];
    if (what === "name") return !w || s?.name !== w.name;
    return briefCell(s, target) !== briefCell(w, target);
  }
  // the strip of the steps over the length: a segment each (named), an edge to drag between two (.brief-step-edge,
  // data-step the later step's index: a slider of the frame it is at)
  function briefStripInner(brief) {
    const pct = (v) => (v / brief.frames * 100).toFixed(2);
    const segs = brief.steps.map((s) => `<span class="brief-step-seg" style="left:${pct(s.from)}%;width:${pct(s.to - s.from)}%" ` +
      `title="${esc(s.name)} · ${briefSecs(s)}">${esc(s.name)}</span>`);
    const edges = brief.steps.slice(1).map((s, k) => `<span class="brief-step-edge" tabindex="0" role="slider" data-act="step-edge" ` +
      `data-step="${k + 1}" style="left:${pct(s.from)}%" aria-label="${esc(brief.steps[k].name)}와 ${esc(s.name)} 사이" ` +
      `aria-valuemin="0" aria-valuemax="${brief.frames}" aria-valuenow="${s.from}" ` +
      `aria-valuetext="${(s.from / BRIEF_FPS).toFixed(2)}초 (${s.from}프레임)"></span>`);
    return segs.join("") + edges.join("");
  }
  // a step's edge (between step i - 1 and step i) to frame f: the step before ends where the step starts, each of
  // them a frame at least. Whether it moved
  function setStepEdge(brief, i, f) {
    const a = brief.steps[i - 1], s = brief.steps[i];
    if (!a || !s) return false;
    const at = Math.min(Math.max(Math.round(f), a.from + 1), s.to - 1);
    if (at === s.from) return false;
    a.to = s.from = at;
    briefSpans(brief);
    return true;
  }
  // step i in two halves, the words of its cells in both (the second named "<name> 2"): what stops it, "" none
  function splitStep(brief, i) {
    const s = brief.steps[i];
    if (!s) return "";
    if (brief.steps.length >= BRIEF_MAX_STEPS) return `단계는 ${BRIEF_MAX_STEPS}개까지입니다`;
    if (s.to - s.from < 2) return "1프레임 단계는 나눌 수 없습니다";
    const mid = s.from + Math.floor((s.to - s.from) / 2);
    brief.steps.splice(i + 1, 0, { name: `${s.name} 2`.slice(0, BRIEF_MAX_STEP_NAME), from: mid, to: s.to, ease: s.ease,
                                   does: { ...s.does } });
    s.to = mid;
    briefSpans(brief);
    return "";
  }
  // step i into the one before it (the first into the next): the earlier's name and ease, the cells of both (two
  // different words "a → b")
  function mergeStep(brief, i) {
    if (brief.steps.length < 2 || !brief.steps[i]) return;
    const lo = i > 0 ? i - 1 : 0, [a, c] = [brief.steps[lo], brief.steps[lo + 1]];
    const does = {};
    for (const t of new Set([...Object.keys(a.does), ...Object.keys(c.does)])) {
      const [x, y] = [briefCell(a, t), briefCell(c, t)];
      const words = x && y && x !== y ? `${x} → ${y}`.slice(0, BRIEF_MAX_DOES) : x || y;
      if (words) does[t] = words;
    }
    brief.steps.splice(lo, 2, { name: a.name, from: a.from, to: c.to, ease: a.ease, does });
    briefSpans(brief);
  }

  // ---- the card
  function openBrief(result, asked) {
    const fresh = (Array.isArray(result.fresh) ? result.fresh : []).filter((n) => typeof n === "string");
    // (ignoreImpossible: 「이 항목은 빼고 만들기」, off each time a card opens; folded: the groups closed by the designer)
    createBrief = { brief: briefClone(result.brief), ai: briefClone(result.brief), face: briefFace(result.face), fresh,
                    fixes: Array.isArray(result.fixes) ? result.fixes : [], usage: result.usage || null, mode: result.mode,
                    asked, picked: result.brief.graphics.find((g) => fresh.includes(g.name))?.name ?? null,
                    own: result.own ?? null,  // (the v of the draft whose own brief this is, opened by 이어서 고치기)
                    ignoreImpossible: false, folded: new Set() };
    briefDrag = null;
    renderBrief();
    if (mode === "create") showCreateDraft();
  }
  // whether the card may add and take away rows: asked with the whole motion. A draft's own brief (이어서 고치기) was not
  // asked here, its scope is not known: its rows stay as they are
  const briefWhole = (b) => !b.own && b.asked.scope?.mode !== "parts";
  // whether the designer changed anything on the card (what 닫기 and 다시 해석 would throw away)
  const briefEdited = (b) => JSON.stringify(b.brief) !== JSON.stringify(b.ai) || b.ignoreImpossible;
  // the card's changes thrown away only with a yes (what: the button's words)
  const briefDiscardOk = (what) => !createBrief || !briefEdited(createBrief) ||
    confirm(`지시서에서 바꾼 내용이 사라집니다. ${what}?`);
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
      fresh: b.fresh, picked: b.picked, imported: briefMark(b)?.name ?? null, whole: briefWhole(b),
      mark: b.asked.mark || "", ignore: b.ignoreImpossible, folded: b.folded,
      busy: !!createJob || !!createBlocked(), fixes: b.fixes, usage: b.usage, mode: b.mode }) : "";
    // (the card's 바로 만들기 and 다시 해석 stopped while nothing is chosen in 고칠 범위; 이대로 만들기 by briefBlock, said)
    if (b) renderCreateForm();
  }
  // a text typed in the card kept without drawing the card again (that would take the focus going on to the next field,
  // or a button being clicked, away): the text fields marked as they differ from the AI's, the graphics' cells as
  // briefSpans filled them, the graphics shown in no step said, and why 이대로 만들기 cannot go (renderCreateForm)
  function briefSoft() {
    const b = createBrief, card = $("create-brief");
    for (const el of card.querySelectorAll('input[data-act="step-does"]')) {
      const v = briefCell(b.brief.steps[Number(el.dataset.step)], el.dataset.target);
      if (el.value.trim() !== v.trim()) el.value = v;
    }
    for (const el of card.querySelectorAll("[data-field]")) el.classList.toggle("changed", briefDiffers(b.brief, b.ai, el.dataset.field));
    // (a step's name typed: the strip over the steps says it too; no edge of it has the focus while a field is typed in)
    const strip = card.querySelector(".brief-strip");
    if (strip) strip.innerHTML = briefStripInner(b.brief);
    for (const el of card.querySelectorAll("[data-unseen]")) {
      const g = b.brief.graphics.find((x) => x.name === el.dataset.unseen);
      el.hidden = !g || briefShown(b.brief, g);
    }
    renderCreateForm();
    return true;
  }
  function briefStatus() {
    const b = createBrief;
    if (b.own) return `v${b.own}의 지시서를 고치는 중 · 새 그림은 이 시안에 있던 것이라 프리뷰에서 고치지 않습니다(카드나 요청 글로 고칩니다).`;
    if (!b.face) return "지시서를 고치는 중 · 이 아바타의 기준점을 받지 못해 새 그림의 자리·영역은 카드에서만 고칩니다.";
    if (!overlayItems(b.brief, b.face, b.fresh).length) return "지시서를 고치는 중 · 프리뷰는 쉬는 자세입니다.";
    return "지시서를 고치는 중 · 새 그림의 점선 상자와 원을 끌어 자리·영역을 정합니다. 카드에서 효과를 고른 채 빈 곳을 끌면 새로 그립니다.";
  }

  // the card's HTML, in groups shown only when the brief has them (each folded or open, `folded` the ones closed):
  // 개요 (the action; 표정 바탕 with a row of the face with a chip), 움직임 and 얼굴 (the rows of the brief: chips to turn on and
  // off, the parts a chip moves too under them; 「+ 부위」 and each row's ✕ when the whole motion was asked: `whole`), 새
  // 그림 (each graphic: kind, place or area, size, move, count), 순서 (the steps: their edges to drag, a row each with a
  // cell for each row and graphic), 길이 (and 반복 when the brief repeats), 추가 지시, 만들 수 없는 항목 (with 「이 항목은 빼고
  // 만들기」, `ignore` ticking it; none to tick when there is nothing to make: `mark` the make's mark counts), then the
  // buttons, a line over them saying why 이대로 만들기 cannot go (renderCreateForm). A field other than the AI's (aiBrief)
  // is marked "changed"; a graphic the AI did not give, as a whole. The AI's and the designer's words (names,
  // descriptions, the note, the action, the steps' names and cells, the asks it cannot make) only ever go through esc.
  // imported: the name of the graphic of the mark brought in (기호 under the base), which has 「원래 크기」 among its sizes
  function briefCardHtml(brief, face, ai, { base = null, continuing = false, fresh = [], picked = null, busy = false, fixes = [],
                                            usage = null, mode: how = "", imported = null, whole = true, mark = "",
                                            ignore = false, folded = new Set() } = {}) {
    const row = (changed, cls, inner, extra = "") => `<div class="${changed ? "changed " : ""}${cls}"${extra}>${inner}</div>`;
    const chip = (act, data, on, text, { title = "", disabled = false } = {}) =>
      `<button type="button" class="brief-chip" data-act="${act}" ${data} aria-pressed="${on}"` +
      `${title ? ` title="${esc(title)}"` : ""}${disabled ? " disabled" : ""}>${esc(text)}</button>`;
    const key = (text) => `<span class="brief-key">${text}</span>`;
    const group = (id, title, inner) => `<details class="brief-group" data-group="${id}"${folded.has(id) ? "" : " open"}>` +
      `<summary>${title}</summary>${inner}</details>`;
    const frames = brief.frames, secs = (f) => `${Number((f / BRIEF_FPS).toFixed(1))}초`;
    const num = (v) => String(Math.round(v * 100) / 100);
    const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
    const samePlace = (g, w) => g.kind === w.kind && g.anchor === w.anchor &&
      JSON.stringify(g.kind === "effect" ? g.box : g.at) === JSON.stringify(w.kind === "effect" ? w.box : w.at);
    const has = (row) => Object.hasOwn(brief.rows, row);
    const out = [];
    out.push(`<div class="brief-head"><b>지시서</b><span class="brief-hint">AI가 채운 값에서 시작합니다. 바꾼 칸은 노란색으로 표시됩니다</span>` +
      `<button type="button" class="link" data-act="close" title="지시서를 닫습니다(만들지 않습니다)">닫기</button></div>`);
    if (brief.note) out.push(`<div class="brief-note">${esc(brief.note)}</div>`);
    // (the parts with no row to change keep to what the make is compared with: the draft gone on from, else the base,
    // else rest)
    const kept = continuing ? "이전 시안" : base ? "베이스" : "쉬는 자세";
    if (!BRIEF_ROWS_OF_PARTS.every((r) => brief.rows[r]?.length)) {
      out.push(`<div class="brief-hint brief-kept">나머지는 ${kept} 그대로 두고 자연스럽게 이어집니다</div>`);
    }
    // 개요
    const feelings = createChoices?.feelings || [];
    const feelingName = (f) => feelings.find((x) => x.id === f)?.label || f;
    const outline = [row(brief.action !== ai.action, "brief-row", key("동작") +
      `<input type="text" class="brief-text" data-act="action" maxlength="${BRIEF_MAX_ACTION}" value="${esc(brief.action)}" ` +
      `placeholder="한 줄로: 무엇을 어떻게 하는지">`, ` data-field="action"`)];
    if (briefFeels(brief)) {  // (a face row with a chip: the server leaves the feeling out with none)
      const ids = feelings.map((f) => f.id), all = brief.feeling && !ids.includes(brief.feeling) ? [...ids, brief.feeling] : ids;
      outline.push(row(brief.feeling !== ai.feeling, "brief-row", key("표정 바탕") + `<select data-act="feeling">` +
        `<option value=""${brief.feeling ? "" : " selected"}>없음</option>${all.map((f) =>
          `<option value="${esc(f)}"${f === brief.feeling ? " selected" : ""}>${esc(feelingName(f))}</option>`).join("")}</select>` +
        `<span class="brief-hint">기존 감정의 표정에서 시작해 얼굴 줄의 칩을 더합니다</span>`));
    }
    out.push(group("outline", "개요", outline.join("")));
    // 움직임 and 얼굴: a row each, its chips (the server's, then any chosen it did not list, by id)
    const rowHtml = (r) => {
      const chosen = brief.rows[r], listed = briefChoices(r), was = Object.hasOwn(ai.rows, r) ? ai.rows[r] : null;
      const ids = [...listed.map((c) => c.id), ...chosen.filter((c) => !listed.some((x) => x.id === c))];
      const also = [...new Set(chosen.flatMap((c) => listed.find((x) => x.id === c)?.also || []))];
      const hint = also.length ? `${also.join(" · ")}도 함께 움직입니다` : chosen.length ? "" : "안 바꿈(칩을 고르면 바꿉니다)";
      return row(!was || !sameSet(chosen, was), "brief-row", key(esc(briefRowName(r))) +
        `<div class="brief-chips">${ids.map((c) => chip("chip", `data-row="${esc(r)}" data-choice="${esc(c)}"`, chosen.includes(c),
          listed.find((x) => x.id === c)?.label || c)).join("")}</div>` +
        (whole ? `<button type="button" class="link brief-x" data-act="row-remove" data-row="${esc(r)}" ` +
          `title="이 줄을 뺍니다(단계 칸도 지웁니다)" aria-label="${esc(briefRowName(r))} 줄 빼기">✕</button>` : "") +
        (hint ? `<span class="brief-hint">${esc(hint)}</span>` : ""), ` data-row="${esc(r)}"`);
    };
    if (BRIEF_MOVE_ROWS.some(has)) out.push(group("moves", "움직임", BRIEF_MOVE_ROWS.filter(has).map(rowHtml).join("")));
    if (BRIEF_FACE_ROWS.some(has)) out.push(group("face", "얼굴", BRIEF_FACE_ROWS.filter(has).map(rowHtml).join("")));
    const missing = [...BRIEF_ROWS.keys()].filter((r) => !has(r));
    if (whole && missing.length) {
      out.push(`<div class="brief-row brief-add-rows">${key("+ 부위")}<div class="brief-chips">${missing.map((r) =>
        chip("row-add", `data-row="${r}"`, false, briefRowName(r), { title: "이 부위의 줄을 더합니다" })).join("")}</div></div>`);
    }
    // 새 그림
    const cards = [];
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
      inner.push(`<p class="brief-warn" data-unseen="${esc(g.name)}"${briefShown(brief, g) ? " hidden" : ""}>보이는 단계가 ` +
        `없습니다. 순서에서 이 그림의 칸을 하나 이상 채워 주세요</p>`);
      inner.push(`<div class="brief-acts">` +
        (fresh1 && face ? `<button type="button" data-act="pick" data-g="${i}" aria-pressed="${picked === g.name}" ` +
          `title="프리뷰에서 이 그림의 상자·원을 강조합니다">${picked === g.name ? "프리뷰에서 고르는 중" : "프리뷰에서 고르기"}</button>` : "") +
        `<button type="button" data-act="remove" data-g="${i}">이 그림 빼기</button></div>`);
      cards.push(row(!was, `brief-graphic${picked === g.name ? " picked" : ""}`, inner.join(""), ` data-g="${i}"`));
    });
    // (「+ 새 그림」 always: in the group with the graphics, under the steps when there are none)
    const add = `<div class="brief-acts"><button type="button" data-act="add"${brief.graphics.length >= BRIEF_MAX_GRAPHICS ? " disabled" : ""} ` +
      `title="새 그림을 직접 더합니다(이름·설명을 묻고, 기호 자리에 기호만큼의 크기로 모든 단계에 보이게 시작합니다)">+ 새 그림</button></div>`;
    if (cards.length) out.push(group("graphics", "새 그림", cards.join("") + add));
    // 순서: the steps over the length (their edges to drag), then a block each, one under another (the card's column is
    // narrow: no table to scroll sideways): its name, time, ease and buttons, then a line for each row with a chip and
    // each graphic. A row with no chip has no line (it is not changed), said once under the strip
    const targets = [...[...BRIEF_ROWS.keys()].filter((r) => has(r) && brief.rows[r].length).map((r) => ({ id: r, label: briefRowName(r) })),
                     ...brief.graphics.map((g, i) => ({ id: `graphic:${g.name}`, label: `새 그림 ${i + 1}`, title: g.name }))];
    const idle = [...BRIEF_ROWS.keys()].filter((r) => has(r) && !brief.rows[r].length).map(briefRowName);
    const steps = brief.steps, many = steps.length > 1;
    const blocks = steps.map((s, i) => {
      const w = ai.steps[i], field = (f) => ` data-field="${esc(f)}"${briefDiffers(brief, ai, f) ? ' class="changed"' : ""}`;
      const lines = targets.map((t) => {
        const f = `cell|${i}|${t.id}`, changed = briefDiffers(brief, ai, f) ? " changed" : "";
        return `<div class="brief-cell${changed}" data-field="${esc(f)}">` +
          `<span class="brief-key"${t.title ? ` title="${esc(t.title)}"` : ""}>${esc(t.label)}</span>` +
          `<input type="text" data-act="step-does" data-step="${i}" data-target="${esc(t.id)}" maxlength="${BRIEF_MAX_DOES}" ` +
          `value="${esc(briefCell(s, t.id))}" placeholder="${t.title ? "숨김" : "쉼"}" aria-label="${esc(s.name)} · ${esc(t.label)}"></div>`;
      }).join("");
      return `<div class="brief-step" data-step="${i}"><div class="brief-step-head">` +
        `<span class="brief-step-no">${i + 1}</span>` +
        `<input type="text" data-act="step-name" data-step="${i}" maxlength="${BRIEF_MAX_STEP_NAME}" value="${esc(s.name)}" ` +
        `aria-label="단계 ${i + 1} 이름"${field(`name|${i}`)}>` +
        `<span class="brief-time${!w || w.from !== s.from || w.to !== s.to ? " changed" : ""}" title="${s.from}–${s.to}프레임">` +
        `${briefSecs(s)}</span>` +
        `<div class="brief-chips${!w || w.ease !== s.ease ? " changed" : ""}">${[...BRIEF_EASES].map(([e, text]) =>
          chip("step-ease", `data-step="${i}" data-ease="${e}"`, s.ease === e, text)).join("")}</div>` +
        `<span class="brief-step-acts"><button type="button" data-act="step-split" data-step="${i}" ` +
        `title="이 단계를 반으로 나눕니다(칸의 글은 두 단계에 모두 남습니다)"${steps.length >= BRIEF_MAX_STEPS ? " disabled" : ""}>나누기</button>` +
        `<button type="button" data-act="step-merge" data-step="${i}" title="${i ? "앞 단계와" : "다음 단계와"} 합칩니다"` +
        `${many ? "" : " disabled"}>합치기</button></span></div>${lines}</div>`;
    }).join("");
    out.push(group("steps", "순서", `<span class="brief-hint">칸에 그 단계에서 할 일을 적습니다. 빈 칸은 쉽니다(새 그림은 숨김). ` +
      `새 그림은 글이 있는 첫 단계부터 마지막 단계까지 보입니다(사이 칸을 비워도 보임).</span>` +
      `<div class="brief-strip">${briefStripInner(brief)}</div>` +
      `<span class="brief-hint">띠의 경계를 끌어 시간을 나눕니다. 경계를 누르고 ←/→로 1프레임씩 옮깁니다(30프레임 = 1초).</span>` +
      (idle.length ? `<span class="brief-hint">칩이 없어 바꾸지 않는 줄: ${esc(idle.join(", "))}</span>` : "") +
      `<div class="brief-steps">${blocks}</div>`));
    if (!cards.length) out.push(add);
    // 길이 (a base keeps its own) and 반복 (only when the brief repeats; ✕ takes it away)
    const locked = !!base, repeats = brief.repeat !== null && brief.repeat !== undefined;
    const length = [row(frames !== ai.frames, "brief-row", key("길이") + `<div class="brief-chips">${BRIEF_LENGTHS.map((f) =>
      chip("frames", `data-frames="${f}"`, f === frames, secs(f), { title: `${f}프레임`, disabled: locked })).join("")}` +
      `<label class="brief-num">직접 <input type="number" data-act="frames-n" min="${BRIEF_FRAMES[0]}" max="${BRIEF_FRAMES[1]}" ` +
      `step="1" value="${frames}"${locked ? " disabled" : ""}> 프레임</label></div>` +
      (locked ? `<span class="brief-hint">베이스 길이 ${frames}프레임(${secs(frames)})으로 정해져 있습니다</span>`
        : `<span class="brief-hint">길이를 바꾸면 단계의 시간이 같은 비율로 늘거나 줄어듭니다</span>`))];
    if (repeats) {
      length.push(row(brief.repeat !== ai.repeat, "brief-row", key("반복") +
        `<input type="number" data-act="repeat" min="1" max="${BRIEF_MAX_REPEAT}" step="1" value="${brief.repeat}"> 번` +
        `<button type="button" class="link brief-x" data-act="repeat" data-clear="1" title="반복을 뺍니다" aria-label="반복 빼기">✕</button>`));
    }
    out.push(group("length", repeats ? "길이 · 반복" : "길이", length.join("")));
    // 추가 지시
    out.push(group("extra", "추가 지시", row(brief.extra !== ai.extra, "brief-row",
      `<textarea data-act="extra" maxlength="${BRIEF_MAX_EXTRA}" rows="2" placeholder="그 밖에 AI에게 전할 말(비워 두어도 됩니다)">` +
      `${esc(brief.extra)}</textarea>`, ` data-field="extra"`)));
    // 만들 수 없는 항목 (the AI's, not to be changed here: 다시 해석 asks anew); with nothing to make, no box to tick
    if (brief.impossible.length) {
      const can = briefMakeable(brief, mark);
      out.push(group("impossible", `만들 수 없는 항목 ${brief.impossible.length}`, `<ul class="brief-asks">${brief.impossible.map((a) =>
        `<li><b>${esc(a.asked)}</b><span class="brief-hint">${esc(a.why)}</span></li>`).join("")}</ul>` +
        (can ? `<label class="brief-check"><input type="checkbox" data-act="impossible-ok"${ignore ? " checked" : ""}> 이 항목은 빼고 만들기</label>`
          : `<p class="brief-warn">${BRIEF_NOTHING}</p>`)));
    }
    if (fixes.length) {
      out.push(`<div class="create-sub"><b>고친 곳 ${fixes.length}</b><ul>${fixes.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`);
    }
    if (usage) out.push(`<div class="create-usage">지시서: ${esc(usageText(usage, how))}</div>`);
    const off = busy ? " disabled" : "";
    out.push(`<p class="brief-block" role="status" hidden></p>`);  // (why 이대로 만들기 cannot go: renderCreateForm)
    out.push(`<div class="brief-buttons"><button type="button" data-act="reask"${off} title="요청 글을 고친 뒤 지시서를 새로 받습니다">다시 해석</button>` +
      `<button type="button" data-act="direct"${off} title="지시서를 쓰지 않고 위의 요청 글로 바로 만듭니다">지시서 없이 바로 만들기</button>` +
      `<button type="button" class="primary" data-act="make"${off} title="이 지시서와 요청 글·이미지로 모션을 만듭니다">이대로 만들기</button></div>`);
    return out.join("");
  }

  // ---- what the card's buttons and fields do (d: the element's dataset; el: the element, for an input's value)
  const briefInt = (v, lo, hi, was) => {
    const n = Math.round(Number(v));
    return Number.isFinite(n) ? Math.min(Math.max(n, lo), hi) : was;
  };
  // the length changed: the steps' edges in the same proportion (each step a frame at least, the last to the end), the
  // graphics' stretches from them (one shown in no step cut into the length)
  function setBriefFrames(b, frames) {
    const brief = b.brief, was = brief.frames, n = brief.steps.length;
    brief.frames = frames;
    let start = 0;
    brief.steps.forEach((s, i) => {
      s.from = start;
      s.to = i === n - 1 ? frames : Math.min(Math.max(Math.round(s.to * frames / was), start + 1), frames - (n - 1 - i));
      start = s.to;
    });
    for (const g of brief.graphics) {
      g.to = Math.min(g.to, frames);
      g.from = Math.min(g.from, g.to - 1);
    }
    briefSpans(brief);
  }
  // the text of a field typed in (an input's or a textarea's value), cut to its limit
  const briefTyped = (el, limit) => String(el?.value ?? "").slice(0, limit);
  async function briefAct(d, el = null) {
    const b = createBrief;
    if (!b) return false;
    const brief = b.brief, g = d.g !== undefined ? brief.graphics[Number(d.g)] : null;
    const step = d.step !== undefined ? brief.steps[Number(d.step)] : null;
    const row = typeof d.row === "string" && BRIEF_ROWS.has(d.row) ? d.row : null;
    switch (d.act) {
      case "chip": {
        if (!row || !Object.hasOwn(brief.rows, row) || typeof d.choice !== "string") return false;
        const chips = brief.rows[row], order = briefChoices(row).map((c) => c.id);
        if (chips.includes(d.choice)) brief.rows[row] = chips.filter((c) => c !== d.choice);
        else if (order.includes(d.choice)) {  // (in the server's order)
          const rank = (c) => (order.includes(c) ? order.indexOf(c) : order.length);
          brief.rows[row] = [...chips, d.choice].sort((x, y) => rank(x) - rank(y));
        } else return false;
        break;
      }
      case "row-add": {  // (asked with the whole motion only; in the rows' order)
        if (!row || Object.hasOwn(brief.rows, row) || !briefWhole(b)) return false;
        brief.rows = Object.fromEntries([...BRIEF_ROWS.keys()].filter((r) => r === row || Object.hasOwn(brief.rows, r))
          .map((r) => [r, r === row ? [] : brief.rows[r]]));
        break;
      }
      case "row-remove": {
        if (!row || !Object.hasOwn(brief.rows, row) || !briefWhole(b)) return false;
        delete brief.rows[row];
        for (const s of brief.steps) delete s.does[row];
        break;
      }
      case "feeling": {
        const v = String(el?.value ?? "");
        if (v && createChoices && !createChoices.feelings.some((f) => f.id === v) && v !== brief.feeling) return false;
        brief.feeling = v || null;
        break;
      }
      // (typed: kept without drawing the card again, briefSoft)
      case "action": brief.action = briefTyped(el, BRIEF_MAX_ACTION); return briefSoft();
      case "extra": brief.extra = briefTyped(el, BRIEF_MAX_EXTRA); return briefSoft();
      case "step-name": if (!step) return false; step.name = briefTyped(el, BRIEF_MAX_STEP_NAME); return briefSoft();
      case "step-does": {
        const t = String(d.target ?? "");
        const known = Object.hasOwn(brief.rows, t) || brief.graphics.some((x) => `graphic:${x.name}` === t);
        if (!step || !known) return false;
        const v = briefTyped(el, BRIEF_MAX_DOES);
        if (v.trim()) step.does[t] = v;
        else delete step.does[t];
        briefSpans(brief);
        return briefSoft();
      }
      case "step-ease": if (!step || !BRIEF_EASES.has(d.ease)) return false; step.ease = d.ease; break;
      case "step-split": {
        if (!step) return false;
        const why = splitStep(brief, Number(d.step));
        if (why) { toast(why); return false; }
        break;
      }
      case "step-merge": if (!step) return false; mergeStep(brief, Number(d.step)); break;
      case "repeat": {
        const v = d.clear ? "" : String(el?.value ?? "").trim();
        brief.repeat = v === "" ? null : briefInt(v, 1, BRIEF_MAX_REPEAT, brief.repeat);
        break;
      }
      case "impossible-ok": b.ignoreImpossible = !!el?.checked; break;
      case "frames": if (!b.asked.base && BRIEF_LENGTHS.includes(Number(d.frames))) setBriefFrames(b, Number(d.frames)); break;
      case "frames-n": if (!b.asked.base) setBriefFrames(b, briefInt(el?.value, BRIEF_FRAMES[0], BRIEF_FRAMES[1], b.brief.frames)); break;
      case "kind": if (g && BRIEF_KINDS.has(d.kind) && g.kind !== d.kind) Object.assign(g, briefKindStart(d.kind, b.face)); break;
      case "size": if (g && (BRIEF_SIZE_NAMES.has(d.size) || d.size === BRIEF_OWN[0])) g.size = d.size; break;
      case "move": if (g && BRIEF_MOVES.has(d.move)) g.move = d.move; break;
      case "count": if (g) g.count = briefInt(el?.value, 1, BRIEF_MAX_PIECES, g.count); break;
      case "pick": if (g) b.picked = b.picked === g.name ? null : g.name; break;
      case "remove": if (g) removeBriefGraphic(b, Number(d.g)); break;
      case "add": return addBriefGraphic();
      case "reask": return askBrief(b.asked.request);  // (askBrief asks before the card's changes go: briefDiscardOk)
      case "direct": return makeMotion();
      case "make": {  // (stopped as the line over the button says: briefBlock)
        const why = briefBlock(b);
        if (why) { toast(why); return false; }
        return makeMotion({ brief: briefSent(brief), ignoreImpossible: b.ignoreImpossible && brief.impossible.length > 0 });
      }
      case "close": if (!briefDiscardOk("닫을까요")) return false; closeBrief(); return true;
      default: return false;
    }
    renderBrief();
    renderBriefOverlay();
    return true;
  }
  // a key on a step's edge: ←/→ moves it a frame (the edge keeps the focus through the card drawn again)
  function briefKey(d, key) {
    const b = createBrief;
    if (!b || d.act !== "step-edge" || (key !== "ArrowLeft" && key !== "ArrowRight")) return false;
    const i = Number(d.step), s = b.brief.steps[i];
    if (!s || i < 1) return false;
    setStepEdge(b.brief, i, s.from + (key === "ArrowRight" ? 1 : -1));
    renderBrief();
    $("create-brief").querySelector(`.brief-step-edge[data-step="${i}"]`)?.focus();
    return true;
  }
  function removeBriefGraphic(b, i) {
    const [g] = b.brief.graphics.splice(i, 1);
    if (!g) return;
    for (const s of b.brief.steps) delete s.does[`graphic:${g.name}`];
    b.fresh = b.fresh.filter((n) => n !== g.name);
    if (b.picked === g.name) b.picked = null;
  }
  // + 새 그림: a name (as the server takes it, and not one the brief has) and a line of what it is asked, then the
  // graphic as motion_brief.default_graphic starts it (a mark at the marks' spot, a mark's size, in place, one), shown
  // in every step (a cell of 「보임」 in each), new on the preview and picked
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
    for (const s of b.brief.steps) s.does[`graphic:${name}`] = BRIEF_SHOWN;
    renderBrief();
    renderBriefOverlay();
    return true;
  }
  (() => {
    const card = $("create-brief");
    card.onclick = (e) => {
      const t = e.target.closest?.("button[data-act]");
      if (t && !t.disabled) { briefAct(t.dataset, t); return; }
      // a group folded or opened (the <details> does it; kept so the card drawn again keeps it)
      const s = e.target.closest?.("summary"), id = s?.parentElement?.dataset.group;
      if (id && createBrief) {
        if (createBrief.folded.has(id)) createBrief.folded.delete(id);
        else createBrief.folded.add(id);
      }
    };
    card.onchange = (e) => {
      const t = e.target;
      if (t.matches?.("input[data-act], select[data-act], textarea[data-act]")) briefAct(t.dataset, t);
    };
    card.onkeydown = (e) => { if (e.target.dataset?.act === "step-edge" && briefKey(e.target.dataset, e.key)) e.preventDefault(); };
    // a step's edge dragged along the strip (the strip follows; the card is drawn again when it is let go)
    let drag = null;
    card.onpointerdown = (e) => {
      const t = e.target.closest?.(".brief-step-edge"), strip = t?.closest(".brief-strip");
      if (!t || !strip || !createBrief || e.button !== 0) return;
      e.preventDefault();
      card.setPointerCapture?.(e.pointerId);
      t.focus();
      drag = { rect: strip.getBoundingClientRect(), step: Number(t.dataset.step), strip };
    };
    card.onpointermove = (e) => {
      if (!drag || !createBrief) return;
      const brief = createBrief.brief;
      if (setStepEdge(brief, drag.step, (e.clientX - drag.rect.left) / drag.rect.width * brief.frames)) {
        drag.strip.innerHTML = briefStripInner(brief);
      }
    };
    card.onpointerup = card.onpointercancel = () => {
      if (!drag) return;
      const { step } = drag;
      drag = null;
      renderBrief();
      card.querySelector(`.brief-step-edge[data-step="${step}"]`)?.focus();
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
