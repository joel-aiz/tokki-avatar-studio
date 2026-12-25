// engine/web/session.js: what the web example does with a chat, without a page: the app's clock, the message list, the
// plans swapped into both engines, the 30 s re-plan, the frame statistics and the autodemo. main.js draws it; the smoke test
// (test/example_smoke.mjs) drives the same code with a fake clock.

export const BLEND = 0.2; // seconds a new plan is blended in over
export const REPLAN_EVERY = 30; // seconds since the last plans before the plans are made again
export const MAX_STEP = 0.1; // the longest frame step the clock takes (a tab that was in the background does not jump)
export const KEEP_RECENT = 6; // messages shown under the bubble
export const DEMO_GAP = 2; // autodemo: seconds between two messages
export const DEMO_WAIT = 35; // autodemo: seconds after the last message (one re-plan happens in it)

// the two avatars of the example: the other on the left, me on the right
export const COMBOS = {
  me: { faceexpression: 'faceexpression001-01', hair: 'hair001', top: 'top003', bottom: 'bottom001' },
  other: { faceexpression: 'faceexpression002-01', hair: 'hair028', setup: 'setup033' },
};

// The chat took a message or began, but the plans for it failed. `stood`: the message or the new chat is in place.
export class PlanError extends Error {
  constructor(cause) {
    super(cause && cause.message ? cause.message : String(cause));
    this.cause = cause;
    this.stood = true;
  }
}

// What an error of a typed message means for the page. The engine tells the kind in the error's name: "Refused" (what was
// typed was not taken: show why, keep the text), "EngineError" (the engine failed: say so, keep the text). A PlanError
// (the message was taken, its plans failed) clears the text: sending it again would double the message.
export const isRefused = (e) => !!e && e.name === 'Refused' || (e instanceof PlanError && isRefused(e.cause));
export const inputOutcome = (e) => {
  const message = String(e && e.message ? e.message : e);
  if (e instanceof PlanError) return { keepText: false, text: message };
  return { keepText: true, text: isRefused(e) ? message : `엔진 오류: ${message}` };
};

const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);

export class ChatSession {
  // makeChat(atOnce, seed) -> a Chat; engines: {me, other} AvatarEngines; now: () => ms for timing; log(line)
  // onError(e): a failure nobody asked for (the 30 s re-plan) is told to the page
  constructor({ makeChat, engines, log = () => {}, onError = () => {}, perfNow = () => performance.now() }) {
    this.makeChat = makeChat;
    this.onError = onError;
    this.said = null; // the line being said, kept while it is
    this.current = null; // {me, other}: the Performance handles of the plans now playing
    this.engines = engines;
    this.log = log;
    this.perfNow = perfNow;
    this.chat = null;
    this.chatCount = 0;
    this.atOnce = true;
    this.now = 0; // the chat's clock: seconds since it was opened, never reset while it lives
    this.lastPlanAt = 0;
    this.messages = []; // {number, mine, text}: the app's own list (the engine keeps a window only)
    this.planMs = null;
    this.frames = [];
    this.frameClock = 0;
    this.error = null;
    this.fixed = null; // {key, name, at, len}: the avatar playing a fixed motion of the bundle (「모션 그대로」), or null
  }

  // a new, empty chat (the old one is freed); the avatars act its first plans from the start
  newChat(atOnce = this.atOnce) {
    return this.#start(atOnce, []);
  }

  // a new chat in which every line of the sample is said (no arrival times: one after the other), acted from the start
  playSample(sample) {
    return this.#start(this.atOnce, sample.lines);
  }

  #start(atOnce, lines) {
    const chat = this.makeChat(atOnce, ++this.chatCount);
    const messages = [];
    const t0 = this.perfNow();
    try {
      for (const l of lines) messages.push({ number: chat.say(l.who === 'me', l.text, undefined, undefined), mine: l.who === 'me', text: l.text });
    } catch (e) {
      chat.free();
      throw e; // the old chat goes on
    }
    const old = this.chat;
    this.chat = chat;
    this.atOnce = atOnce;
    this.messages = messages;
    this.now = 0;
    this.error = null;
    if (old) old.free();
    // the new chat stands from here on; when its first plans fail the avatars stay on the plans they had (read from the
    // start of those) and the error says PlanError with `stood`
    try {
      return this.#replan(t0, lines.length ? `sample of ${lines.length} lines` : 'new chat');
    } catch (e) {
      throw new PlanError(e);
    }
  }

  // a typed message; empty text does nothing (null). Throws the engine's error and changes nothing when the chat refuses.
  // When the message was taken but its plans failed, throws a PlanError (the message is in the chat and the list).
  say(mine, text) {
    const trimmed = text.trim();
    if (!trimmed || !this.chat) return null;
    const t0 = this.perfNow();
    const number = this.chat.say(mine, trimmed, this.now, undefined);
    this.messages.push({ number, mine, text: trimmed });
    try {
      return this.#replan(t0, `message ${number}`);
    } catch (e) {
      throw new PlanError(e);
    }
  }

  // 「중단」: the message being said is cut off, those still waiting are not acted, and both avatars go over to waiting
  // over the chat's own blend. False (nothing done) when they were waiting already. When the chat was interrupted but
  // its plans failed, throws a PlanError (the chat stands interrupted).
  interrupt() {
    if (!this.chat) return false;
    const t0 = this.perfNow();
    if (!this.chat.interrupt(this.now)) return false;
    this.said = null;
    try {
      this.#replan(t0, 'interrupt', this.chat.interruptBlend());
    } catch (e) {
      throw new PlanError(e);
    }
    return true;
  }

  // 「지시」: an avatar (`mine`) is directed with one of the bundle's presets ("event_typing" ...) now, or lets go of the one
  // it holds till it is released (`id` null). False (nothing done) for a release when it holds none. Throws the engine's
  // error and changes nothing when the chat refuses; a PlanError when the plans failed after.
  direct(mine, id) {
    if (!this.chat) return false;
    const t0 = this.perfNow();
    if (id === null) {
      if (!this.chat.release(mine, this.now)) return false;
    } else {
      this.chat.directPreset(mine, id, this.now);
    }
    try {
      this.#replan(t0, id === null ? 'release' : `direct ${id}`);
    } catch (e) {
      throw new PlanError(e);
    }
    return true;
  }

  // the ids of the bundle's presets of a group: "event" (what an app directs at the events of its screen), "motion" (the
  // motion tab's expressions, each alone) or "idle"
  presets(group = 'event') {
    return this.chat ? JSON.parse(this.chat.presetsJson(group)) : [];
  }

  // the names of the fixed motions an avatar can play as they are: the bundle's (the studio's motion tab), or its worn outfit's
  fixedMotions(mine = true) {
    return JSON.parse(this.engines[mine ? 'me' : 'other'].motionNamesJson());
  }

  // an avatar (`mine`) wears an outfit of parts v2 (a WornBody), or its own clothes again (null), and goes on with the plan
  // it had (a fixed motion it played ends: it was the other clothes')
  wear(mine, body) {
    const key = mine ? 'me' : 'other';
    const engine = this.engines[key];
    if (body) engine.wear(body); else engine.takeOff();
    if (this.fixed?.key === key) this.fixed = null;
    if (this.current) engine.playBlended(this.current[key], BLEND); // (nothing plays: from its start, at once)
    engine.seek(this.now);
  }

  // 「모션 그대로」: an avatar (`mine`) plays a fixed motion of the bundle as it is, blended in from what it shows now; when
  // the motion is over it goes back to the chat's plan (waiting). Acting and a fixed motion never play at once: a message,
  // a direction or an interrupt ends the motion, only the 30 s re-plan leaves it. Throws the engine's error ("Refused"
  // for a name the bundle has not) and changes nothing. Returns the motion's length in seconds.
  playFixed(mine, name) {
    const key = mine ? 'me' : 'other';
    const engine = this.engines[key];
    engine.seek(this.now);
    engine.playMotion(name, this.now, BLEND);
    if (this.fixed && this.fixed.key !== key) this.#endFixed();
    this.fixed = { key, name, at: this.now, len: engine.motionDuration(name) };
    this.log(`fixed motion ${name} (${key}, ${this.fixed.len.toFixed(2)} s, at ${this.now.toFixed(1)} s)`);
    return this.fixed.len;
  }

  // the avatar of the fixed motion goes back to the chat's plan (none yet: it is stopped, at rest)
  #endFixed() {
    const { key, name } = this.fixed;
    this.fixed = null;
    const engine = this.engines[key];
    engine.seek(this.now);
    if (this.current) engine.playBlended(this.current[key], BLEND);
    else engine.stop();
    this.log(`fixed motion done: ${name} (${key}, at ${this.now.toFixed(1)} s)`);
  }

  // the clock moves by `dt` seconds (clamped); the plans are made again every REPLAN_EVERY seconds. A failing re-plan is
  // told to onError and logged; the avatars go on with their plans and the next try is REPLAN_EVERY seconds later.
  advance(dt) {
    if (!(dt > 0)) return;
    this.now += Math.min(dt, MAX_STEP);
    // (a worn outfit's motion begins after the gesture it cut: the engine tells when it is over)
    if (this.fixed && this.now - this.fixed.at >= this.fixed.len && !this.engines[this.fixed.key].playing()) this.#endFixed();
    if (this.chat && this.now - this.lastPlanAt >= REPLAN_EVERY) {
      this.lastPlanAt = this.now;
      try {
        this.#replan(this.perfNow(), 're-plan');
      } catch (e) {
        this.log(`re-plan failed: ${e && e.message ? e.message : e}`);
        this.onError(e);
      }
    }
  }

  // both plans of the chat at `now` swapped into the engines. The engine keeps its own copy of a plan, but the session keeps
  // the handles of the plans now playing (`current`) so that a failed second swap can put the first engine back; every
  // handle is freed once: the new ones when they are not kept, the old ones when the new ones took over.
  #replan(t0, why, blend = BLEND) {
    this.lastPlanAt = this.now;
    // the avatar playing a fixed motion keeps it through the 30 s re-plan (it takes the new plan when the motion ends);
    // anything else ends the motion
    const keep = why === 're-plan' && this.fixed ? this.fixed.key : null;
    const handles = this.chat.plans(this.now);
    let me = null, other = null;
    try {
      me = handles.takeMe();
      other = handles.takeOther();
      for (const k of ['other', 'me']) this.engines[k].seek(this.now);
      if (keep !== 'other') this.engines.other.playBlended(other, blend);
      try {
        if (keep !== 'me') this.engines.me.playBlended(me, blend);
      } catch (e) {
        // the other avatar goes back to the plan it had (none yet, as in a new chat: it is stopped, at rest)
        if (keep !== 'other') try {
          if (this.current) this.engines.other.playBlended(this.current.other, BLEND);
          else this.engines.other.stop();
        } catch (rollback) {
          this.log(`rollback failed: ${rollback && rollback.message ? rollback.message : rollback}`);
        }
        throw e;
      }
      const old = this.current;
      if (!keep && this.fixed) {
        this.log(`fixed motion cut: ${this.fixed.name} (${this.fixed.key}, ${why})`);
        this.fixed = null;
      }
      this.current = { me, other };
      me = other = null;
      if (old) { old.me.free(); old.other.free(); }
    } finally {
      if (me) me.free();
      if (other) other.free();
      handles.free();
    }
    this.planMs = this.perfNow() - t0;
    this.log(`plan ${this.planMs.toFixed(1)} ms (${why}, at ${this.now.toFixed(1)} s)`);
    return this.planMs;
  }

  // the line being said now: {mine, text} or null. The text is the engine's line (tags and the like removed), cut at the
  // characters said by code points. The engine's lines are read when the line being said changes, not on every frame.
  bubble() {
    if (!this.chat) return null;
    const number = this.chat.saidLine(this.now);
    if (number < 0) return null;
    if (this.said === null || this.said.number !== number || this.said.chat !== this.chat) {
      let line = null;
      try { line = JSON.parse(this.chat.linesJson()).find((l) => l.number === number) ?? null; } catch { /* the text as typed below */ }
      const m = line ? null : this.messages.find((x) => x.number === number);
      if (!line && !m) return null;
      this.said = { chat: this.chat, number, mine: line ? line.mine : m.mine, chars: [...(line ? line.text : m.text)] };
    }
    const s = this.said;
    return { mine: s.mine, text: this.atOnce ? s.chars.join('') : s.chars.slice(0, this.chat.saidChars(this.now)).join('') };
  }

  recent() {
    return this.messages.slice(-KEEP_RECENT);
  }

  // the time one frame of both avatars took (seek + render); one log line per second of the clock
  frameDone(ms, dt) {
    this.frames.push(ms);
    if (this.frames.length > 30) this.frames.shift();
    this.frameClock += Math.min(Math.max(dt, 0), MAX_STEP);
    if (this.frameClock >= 1) {
      this.frameClock -= 1;
      this.log(`frame ${this.frameMs().toFixed(1)} ms (two avatars, mean of ${this.frames.length})`);
    }
  }

  frameMs() {
    return mean(this.frames);
  }

  status() {
    const plan = this.planMs === null ? '-' : this.planMs.toFixed(1);
    return `계획 ${plan} ms · 그리기 ${this.frameMs().toFixed(1)} ms (두 명)`;
  }

  dispose() {
    if (this.chat) this.chat.free();
    this.chat = null;
    if (this.current) { this.current.me.free(); this.current.other.free(); }
    this.current = null;
    this.fixed = null;
  }
}

// ?autodemo=1: the lines of a sample sent one by one as typed messages DEMO_GAP seconds apart, then DEMO_WAIT seconds of
// waiting (one re-plan), then "autodemo done". tick() after every advance of the session's clock.
export class Autodemo {
  constructor(session, lines, log = () => {}) {
    this.session = session;
    this.lines = lines;
    this.log = log;
    this.start = session.now;
    this.sent = 0;
    this.lastSentAt = null;
    this.finished = false;
    this.log(`autodemo start: ${lines.length} lines`);
  }

  tick() {
    if (this.finished) return;
    const s = this.session;
    const elapsed = s.now - this.start;
    while (this.sent < this.lines.length && elapsed >= this.sent * DEMO_GAP) {
      const l = this.lines[this.sent];
      try {
        s.say(l.who === 'me', l.text);
      } catch (e) {
        this.finished = true;
        this.log(`autodemo failed at line ${this.sent}: ${e && e.message ? e.message : e}`);
        return;
      }
      this.sent++;
      this.lastSentAt = s.now;
    }
    if (this.sent === this.lines.length && s.now - this.lastSentAt >= DEMO_WAIT) {
      this.finished = true;
      this.log('autodemo done');
    }
  }
}
