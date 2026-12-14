// The rig engine prototype: an avatar drawn and moved in the browser, every frame, from its rig package
// (pipeline/rig_package.py) and the face's channel tables. What the pipeline bakes into Lottie (export_lottie) is
// evaluated here instead, so a control moves the avatar at once: the reference for the real-time engine to come
// (docs/face-acting.md 단계 6).
//
//   const engine = new RigEngine(pkg, tables);
//   engine.setTarget({ face: {gaze_x: .5}, feel: {joy: .8}, look: {x, y, head}, arms: {L: [0, fore], R: [...]},
//                      legs: {L: [thigh, shin], R: [...]}, heart });
// The joints and how far they turn are the pipeline's (joint_rules.py, in pkg.joints): the shoulders stay put, the
// elbows, the hips and the knees turn; under a skirt the legs turn as far as they stay inside it (pkg.legLimits).
//   engine.start(canvas)  // draws every frame, the pose easing toward the target (engine.follow: seconds)
(function (global) {
  "use strict";
  const DEG = Math.PI / 180;
  // 3x3 affine as [a, b, c, d, e, f] (x' = a x + c y + e, y' = b x + d y + f), as the canvas takes it
  const I = [1, 0, 0, 1, 0, 0];
  const mul = (m, n) => [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
                         m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
  const inv = (m) => {
    const det = m[0] * m[3] - m[1] * m[2];
    return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det,
            (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
  };
  const T = (x, y) => [1, 0, 0, 1, x, y];
  const R = (deg) => { const c = Math.cos(deg * DEG), s = Math.sin(deg * DEG); return [c, s, -s, c, 0, 0]; };
  const S = (sx, sy) => [sx, 0, 0, sy, 0, 0];
  const apply = (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  // a point turned about a center by degrees (clockwise on the page, as the bones turn: auto_rig._turned)
  const turned = (p, c, deg) => { const [x, y] = apply(R(deg), p[0] - c[0], p[1] - c[1]); return [x + c[0], y + c[1]]; };

  class RigEngine {
    constructor(pkg, tables) {
      this.pkg = pkg;
      this.tables = tables;
      this.follow = 0.06;  // s: how fast the shown pose catches up with the target (a joystick eased, not jumped)
      this.target = RigEngine.emptyPose();
      this.pose = RigEngine.emptyPose();
      this.visibleAtRest = new Set(tables.visibleAtRest);
      // per item: its bones, parents first
      this.items = pkg.items.map((it) => {
        const order = [], seen = new Set();
        const visit = (n) => { if (seen.has(n) || !it.bones[n]) return; const p = it.bones[n].parent; if (p) visit(p); seen.add(n); order.push(n); };
        Object.keys(it.bones).forEach(visit);
        return { bones: it.bones, order };
      });
      // morph targets as offsets from the rest shape
      for (const l of pkg.layers) {
        if (!l.morph) continue;
        l.morphDelta = {};
        for (const [t, shape] of Object.entries(l.morph)) {
          l.morphDelta[t] = shape.map((subs, pi) => subs.map((pts, si) => {
            const rest = l.paths[pi]?.subs[si]?.pts;
            return rest ? pts.map((p, k) => p.map((v, j) => v - (rest[k] ? rest[k][j] : v))) : null;
          }));
        }
      }
    }
    static emptyPose() { return { face: {}, feel: {}, look: { x: 0, y: 0, head: 0 }, arms: { L: [0, 0], R: [0, 0] },
                                  legs: { L: [0, 0], R: [0, 0] }, heart: 0, marks: [], effects: [] }; }
    // a leg's (thigh, shin) within the rules and the avatar's own limits (joint_rules.clean_leg)
    cleanLeg(side, leg) {
      const j = this.pkg.joints, lim = this.pkg.legLimits || {};
      if (!j || this.pkg.motionType === "legfix") return [0, 0];  // (an outfit of too many points: the legs stay still)
      let [lo, hi] = j.hip[side];
      const out = lim.hipOut ?? Infinity, inn = lim.hipIn ?? Infinity, knee = Math.min(j.knee[side][1], lim.knee ?? Infinity);
      if (side === "L") { lo = Math.max(lo, -inn); hi = Math.min(hi, out); } else { lo = Math.max(lo, -out); hi = Math.min(hi, inn); }
      return [clamp(leg?.[0] || 0, lo, hi), clamp(leg?.[1] || 0, -knee, knee)];
    }
    setTarget(t) {
      const fixed = !["human", "legfix"].includes(this.pkg.motionType || "human");  // (a special item, an animal suit: the arms stay put)
      const fore = (s) => { const r = this.pkg.joints?.elbow?.[s]; const v = fixed ? 0 : t.arms?.[s]?.[1] || 0; return r ? clamp(v, r[0], r[1]) : v; };
      this.target = { face: { ...(t.face || {}) }, feel: { ...(t.feel || {}) }, look: { x: 0, y: 0, head: 0, ...(t.look || {}) },
                      arms: { L: [0, fore("L")], R: [0, fore("R")] },  // (the shoulders stay put)
                      legs: { L: this.cleanLeg("L", t.legs?.L), R: this.cleanLeg("R", t.legs?.R) }, heart: t.heart ? 1 : 0,
                      marks: [...(t.marks || [])], effects: [...(t.effects || [])] };
    }
    snap() { this.pose = JSON.parse(JSON.stringify(this.target)); }
    // the shown pose a step closer to the target
    ease(dt) {
      const k = this.follow > 0 ? 1 - Math.exp(-dt / this.follow) : 1;
      const step = (from, to) => {
        const out = {};
        for (const key of new Set([...Object.keys(from), ...Object.keys(to)])) {
          const v = lerp(from[key] || 0, to[key] || 0, k);
          if (Math.abs(v) > 1e-4 || key in to) out[key] = v;
        }
        return out;
      };
      const p = this.pose, t = this.target;
      p.face = step(p.face, t.face); p.feel = step(p.feel, t.feel);
      for (const key of ["x", "y", "head"]) p.look[key] = lerp(p.look[key], t.look[key], k);
      for (const s of ["L", "R"]) for (const i of [0, 1]) {
        p.arms[s][i] = lerp(p.arms[s][i], t.arms[s][i], k);
        p.legs[s][i] = lerp(p.legs[s][i], t.legs[s][i], k);
      }
      p.heart = lerp(p.heart, t.heart, k);
      p.marks = t.marks; p.effects = t.effects;  // shown as they are held (their motions play them: ▶ 재생)
    }

    // a channel's (or a feeling's) answer at a value: its sampled answers interpolated
    answer(key, v) {
      const tab = this.tables.keys[key];
      if (!tab || !v) return null;
      const vs = tab.values;
      let i = 0;
      while (i < vs.length - 2 && vs[i + 1] < v) i++;
      const t = clamp((v - vs[i]) / (vs[i + 1] - vs[i] || 1), 0, 1);
      const a = tab.at[i], b = tab.at[i + 1];
      const out = { bones: {}, morphs: {}, opacity: {}, tints: {} };
      for (const bone of new Set([...Object.keys(a.bones || {}), ...Object.keys(b.bones || {})])) {
        const x = (a.bones || {})[bone] || [0, 0, 0, 1, 1], y = (b.bones || {})[bone] || [0, 0, 0, 1, 1];
        out.bones[bone] = x.map((xv, j) => lerp(xv, y[j], t));
      }
      for (const part of new Set([...Object.keys(a.morphs || {}), ...Object.keys(b.morphs || {})])) {
        const x = (a.morphs || {})[part] || {}, y = (b.morphs || {})[part] || {};
        out.morphs[part] = {};
        for (const tg of new Set([...Object.keys(x), ...Object.keys(y)])) out.morphs[part][tg] = lerp(x[tg] || 0, y[tg] || 0, t);
      }
      for (const part of new Set([...Object.keys(a.opacity || {}), ...Object.keys(b.opacity || {})])) {
        const rest = this.visibleAtRest.has(part) ? 100 : 0;
        out.opacity[part] = lerp((a.opacity || {})[part] ?? rest, (b.opacity || {})[part] ?? rest, t);
      }
      for (const role of new Set([...Object.keys(a.tints || {}), ...Object.keys(b.tints || {})])) {
        const x = (a.tints || {})[role], y = (b.tints || {})[role];
        out.tints[role] = [(x || y)[0], lerp(x ? x[1] : 0, y ? y[1] : 0, t)];
      }
      return out;
    }
    // the rig controls of a pose: every channel's and feeling's answer added up, the arms and the rules around them
    controls(pose) {
      const c = { bones: {}, morphs: {}, opacity: {}, tints: {} };
      const face = { ...pose.face };
      const look = pose.look, lh = this.tables.look.head;  // face_channels.look_at
      face.gaze_x = (face.gaze_x || 0) + look.x; face.gaze_y = (face.gaze_y || 0) + look.y;
      face.head_turn = (face.head_turn || 0) + lh[0] * look.x * look.head;
      face.head_pitch = (face.head_pitch || 0) + lh[1] * look.y * look.head;
      const keys = [...Object.entries(face), ...Object.entries(pose.feel).map(([k, v]) => ["expr:" + k, v])];
      const held = [...(pose.marks || []).map((n) => this.tables.marks?.[n]), ...(pose.effects || []).map((n) => this.tables.effects?.[n])];
      const opacity = {};
      for (const [k, v] of [...keys, ...held.filter(Boolean).map((h) => [h, 1])]) {
        const a = typeof k === "string" ? this.answer(k, v) : { bones: {}, morphs: {}, opacity: {}, tints: {}, ...k };
        if (!a) continue;
        for (const [b, m] of Object.entries(a.bones)) {
          const got = c.bones[b] || [0, 0, 0, 1, 1];
          c.bones[b] = [got[0] + m[0], got[1] + m[1], got[2] + m[2], got[3] * m[3], got[4] * m[4]];
        }
        for (const [part, ts] of Object.entries(a.morphs)) {
          const got = c.morphs[part] || (c.morphs[part] = {});
          for (const [t, w] of Object.entries(ts)) got[t] = (got[t] || 0) + w;
        }
        for (const [part, o] of Object.entries(a.opacity)) (opacity[part] || (opacity[part] = [])).push(o);
        for (const [role, [hex, amt]] of Object.entries(a.tints)) {
          const got = c.tints[role] || (c.tints[role] = [hex, 0]);
          got[1] += amt;
        }
      }
      // a part shown by one channel and hidden by none stays shown: the value furthest from its rest
      for (const [part, os] of Object.entries(opacity)) c.opacity[part] = this.visibleAtRest.has(part) ? Math.min(...os) : Math.max(...os);
      // the arms (upper arm L turns clockwise to go out, R the other way: motions.breath_arms)
      const [upL, foreL] = pose.arms.L, [upR, foreR] = pose.arms.R;
      const addRot = (b, deg) => { if (!deg) return; const got = c.bones[b] || [0, 0, 0, 1, 1]; got[2] += deg; c.bones[b] = got; };
      addRot("upperarm_L", upL); addRot("upperarm_R", -upR); addRot("forearm_L", foreL); addRot("forearm_R", foreR);
      for (const s of ["L", "R"]) { addRot("thigh_" + s, pose.legs[s][0]); addRot("shin_" + s, pose.legs[s][1]); }
      // an arm folded in front of the body: its copies (motions.think; the left arm's under the right's). forearm_R
      // turns + to fold in, forearm_L - (joint_rules.fold)
      const j = this.pkg.joints || { foldFrom: 0.5, frontLineFrom: 40 };
      for (const [s, fold] of [["L", -foreL], ["R", foreR]]) {
        const af = this.pkg.armFront[s] || (s === "R" ? this.pkg.armFront : null);
        if (!af || fold <= j.foldFrom) continue;
        c.opacity[af.copies] = 100;
        c.opacity[fold > j.frontLineFrom ? af.line : af.edge] = 100;
      }
      // what the hands hold goes while they move (motions.with_held: an arm bone turned past 10 degrees)
      const moving = (side) => side.some((s) => Math.abs(pose.arms[s][0]) > 0.5 || Math.abs(pose.arms[s][1]) > 0.5);
      const gone = (side) => Math.max(...side.map((s) => Math.max(Math.abs(pose.arms[s][0]), Math.abs(pose.arms[s][1]))));
      c.opacity[this.pkg.held.R] = 100 * clamp(1 - gone(["R"]) / 10, 0, 1);
      c.opacity[this.pkg.held.LR] = 100 * clamp(1 - gone(["L", "R"]) / 10, 0, 1);
      if (this.pkg.held.L) c.opacity[this.pkg.held.L] = 100 * clamp(1 - gone(["L"]) / 10, 0, 1);  // (the left hand's alone)
      if (this.pkg.held.all) {  // a box carried in both arms: gone while an arm or a leg moves (motions.HELD_ALL)
        const legs = Math.max(...["L", "R"].map((s) => Math.max(Math.abs(pose.legs[s][0]), Math.abs(pose.legs[s][1]))));
        c.opacity[this.pkg.held.all] = 100 * clamp(1 - Math.max(gone(["L", "R"]), legs) / 10, 0, 1);
      }
      void moving;
      // the heart past the fingertips (drawn there as the thanks lays the hand: moved to where it is past them now,
      // the way the forearm points: rig_pose.heart_at)
      if (pose.heart > 0.01 && this.pkg.arms) {
        const a = this.pkg.arms, reach = a.heartReach || 0;
        const heart = (up, fore) => {
          const hand = turned(turned(a.hand, a.elbow, fore), a.shoulder, up), elbow = turned(a.elbow, a.shoulder, up);
          const d = Math.hypot(hand[0] - elbow[0], hand[1] - elbow[1]) || 1;
          const past = [hand[0] + (hand[0] - elbow[0]) / d * reach, hand[1] + (hand[1] - elbow[1]) / d * reach];
          const t = clamp(-fore / (a.heartRaised || 90), 0, 1), held = a.heartHeld || [0, 0];  // raised: as 한 손 들기 holds it
          return [past[0] + t * (hand[0] + held[0] - past[0]), past[1] + t * (hand[1] + held[1] - past[1])];
        };
        const now = heart(upR, foreR), laid = heart(...this.pkg.thanksArm), s = Math.min(1, 0.2 + pose.heart);
        c.opacity.thanks_heart = 100 * Math.min(1, 2 * pose.heart);
        c.bones.thanks_heart = [now[0] - laid[0], now[1] - laid[1], 0, s, s];
      }
      return c;
    }

    // world matrices of every item's bones for the controls
    matrices(c) {
      return this.items.map((it) => {
        const w = {};
        for (const n of it.order) {
          const b = it.bones[n], [px, py] = b.pivot, m = c.bones[n] || [0, 0, 0, 1, 1];
          const local = mul(mul(mul(T(px + m[0], py + m[1]), R(m[2])), S(m[3], m[4])), T(-px, -py));
          w[n] = b.parent && w[b.parent] ? mul(w[b.parent], local) : local;
        }
        return w;
      });
    }

    draw(ctx, width, height) {
      const c = this.controls(this.pose);
      this.lastControls = c;
      const W = this.pkg.canvas[0], H = this.pkg.canvas[1];
      const k = Math.min(width / W, height / H);
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.translate((width - W * k) / 2, (height - H * k) / 2);
      ctx.scale(k, k);
      const view = ctx.getTransform();
      const worlds = this.matrices(c);
      for (let li = this.pkg.layers.length - 1; li >= 0; li--) {  // back to front
        const l = this.pkg.layers[li];
        let op = l.opacity;
        if (!l.fixed) op = (l.alias != null && l.alias in c.opacity) ? c.opacity[l.alias] : (l.name in c.opacity ? c.opacity[l.name] : l.opacity);
        // a face item fading while a fixed motion's face is on: its opacity in place of the layer's (fragments.compose_layers)
        if (c.itemOpacity && l.itemIndex in c.itemOpacity) op = c.itemOpacity[l.itemIndex];
        if (op <= 0.5) continue;
        const w = worlds[l.itemIndex], bone = w[l.bone] || I;
        let m, pts = null;
        if (l.skinned) {  // linear blend skinning in the base bone's space, drawn with the base bone
          const baseInv = inv(bone);
          const rel = {};
          for (const b of l.skinBones) rel[b] = mul(baseInv, w[b] || I);
          pts = l.paths.map((p, pi) => p.subs.map((s, si) => {
            const wt = p.weights[si];
            return s.pts.map((q, qi) => {
              const out = [0, 0, 0, 0, 0, 0];
              for (const [b, ws] of Object.entries(wt)) {
                const x = ws[qi * 3], y = ws[qi * 3 + 1], z = ws[qi * 3 + 2];
                const M = rel[b] || I;
                if (x) { const [a, bb] = apply(M, q[0], q[1]); out[0] += x * a; out[1] += x * bb; }
                if (y) { const [a, bb] = apply(M, q[2], q[3]); out[2] += y * a; out[3] += y * bb; }
                if (z) { const [a, bb] = apply(M, q[4], q[5]); out[4] += z * a; out[5] += z * bb; }
              }
              return out;
            });
          }));
          m = bone;
        } else {
          m = mul(bone, T(l.x, l.y));
          const weights = c.morphs[l.name] || (l.follow ? c.morphs[l.follow] : null);
          if (l.morphDelta && weights) {
            pts = l.paths.map((p, pi) => p.subs.map((s, si) => s.pts.map((q, qi) => {
              const out = q.slice();
              for (const [t, wv] of Object.entries(weights)) {
                const d = l.morphDelta[t]?.[pi]?.[si]?.[qi];
                if (d && wv) for (let j = 0; j < 6; j++) out[j] += wv * d[j];
              }
              return out;
            })));
          }
        }
        ctx.setTransform(view);
        ctx.transform(...m);
        for (let pi = 0; pi < l.paths.length; pi++) {
          const p = l.paths[pi];
          const path = new Path2D();
          const subs = pts ? pts[pi] : p.subs.map((s) => s.pts);
          subs.forEach((sp, si) => {
            if (!sp.length) return;
            path.moveTo(sp[0][0], sp[0][1]);
            for (let q = 1; q < sp.length; q++) path.bezierCurveTo(sp[q - 1][4], sp[q - 1][5], sp[q][2], sp[q][3], sp[q][0], sp[q][1]);
            if (p.subs[si].closed) {
              const last = sp[sp.length - 1];
              path.bezierCurveTo(last[4], last[5], sp[0][2], sp[0][3], sp[0][0], sp[0][1]);
              path.closePath();
            }
          });
          const alpha = (op / 100) * p.opacity;
          if (p.fill) {
            let rgb = p.fill;
            const tint = p.role && c.tints[p.role];
            if (tint && tint[1]) {  // toward the tint by its amount, shifted as the palette shifted the role's color
              const src = this.pkg.roles[p.role], to = hexRgb(tint[0]);
              rgb = rgb.map((v, i) => clamp(v + tint[1] * (to[i] - src[i]), 0, 1));
            }
            ctx.globalAlpha = alpha * p.fillOpacity;
            ctx.fillStyle = css(rgb);
            ctx.fill(path, p.evenodd ? "evenodd" : "nonzero");
          }
          if (p.stroke) {
            ctx.globalAlpha = alpha * p.strokeOpacity;
            ctx.strokeStyle = css(p.stroke);
            ctx.lineWidth = p.strokeWidth; ctx.lineCap = p.lineCap; ctx.lineJoin = p.lineJoin;
            ctx.stroke(path);
          }
        }
      }
      ctx.restore();
    }

    // draw every frame onto a canvas (sized to its box), easing toward the target
    start(canvas) {
      this.stop();
      const ctx = canvas.getContext("2d");
      let last = performance.now();
      const loop = (now) => {
        const dpr = window.devicePixelRatio || 1;
        const w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
        if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
        this.ease(Math.min(0.1, (now - last) / 1000));
        last = now;
        const t0 = performance.now();
        this.draw(ctx, w, h);
        this.drawMs = performance.now() - t0;
        this.frames = (this.frames || 0) + 1;
        this._raf = requestAnimationFrame(loop);
      };
      this._raf = requestAnimationFrame(loop);
    }
    stop() { if (this._raf) cancelAnimationFrame(this._raf); this._raf = 0; }
  }
  const hexRgb = (h) => { const s = h.replace("#", ""); return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16) / 255); };
  const css = (rgb) => `rgb(${Math.round(rgb[0] * 255)},${Math.round(rgb[1] * 255)},${Math.round(rgb[2] * 255)})`;
  global.RigEngine = RigEngine;
})(typeof window !== "undefined" ? window : globalThis);
