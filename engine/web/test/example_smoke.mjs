// The call sequence of engine/web/main.js, run under Node: a chat acted by two engines (a typed message, a sample, the 30 s
// re-plan, the autodemo with a fake clock), through the same engine/web/session.js the page uses.
// usage: node engine/web/test/example_smoke.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine, Chat } = wasm.default ?? wasm;
const { ChatSession, Autodemo, COMBOS, REPLAN_EVERY, DEMO_GAP, DEMO_WAIT } = await import(path.join(here, '../session.js'));
const fail = (m) => { console.error('FAIL: ' + m); process.exit(1); };
const check = (ok, m) => { if (!ok) fail(m); };

const builder = new BundleBuilder();
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
for (const f of walk(path.join(out, 'bundle'))) builder.addFile(path.relative(path.join(out, 'bundle'), f).split(path.sep).join('/'), fs.readFileSync(f));
const bundle = builder.build();
const samples = JSON.parse(fs.readFileSync(path.join(out, 'planner/chat_samples.json'), 'utf8'));
check(samples.length > 0 && samples[0].lines.length > 0, 'chat_samples.json has no sample');
const keys = ['other', 'me'];
const newEngines = () => Object.fromEntries(keys.map((k) => [k, new AvatarEngine(bundle, JSON.stringify(COMBOS[k]))]));
const W = 545, H = 763;
// a frame is not only background when a pixel differs from the corner's
const notBackground = (e) => { const px = e.frameCopy(); return px.some((v, k) => k > 3 && v !== px[k % 4]); };
const draw = (engines, t) => {
  for (const k of keys) {
    engines[k].seek(t);
    engines[k].render(W, H);
    check(engines[k].frameLen() === W * H * 4, `${k} t=${t}: frame length ${engines[k].frameLen()}`);
  }
};

// 1. the bare API, as the page calls it: three messages with rising times, plans swapped blended into two engines
{
  const engines = newEngines();
  const chat = new Chat(bundle);
  let t0 = performance.now();
  chat.say(false, '하이! 오랜만이다.', 1.0, undefined);
  let plans = chat.plans(1.0);
  const planMs = [];
  const swap = (now) => {
    const both = chat.plans(now);
    const me = both.takeMe(), other = both.takeOther();
    engines.other.seek(now); engines.me.seek(now);
    engines.other.playBlended(other, 0.2);
    engines.me.playBlended(me, 0.2);
    me.free(); other.free(); both.free();
  };
  plans.takeMe().free(); plans.takeOther().free(); plans.free();
  swap(1.0);
  planMs.push(performance.now() - t0);
  for (const [mine, text, at] of [[true, '와 진짜 오랜만이야! 잘 지냈어?', 4.0], [false, '응 잘 지냈지. 너는?', 8.0]]) {
    t0 = performance.now();
    chat.say(mine, text, at, undefined);
    swap(at);
    planMs.push(performance.now() - t0);
  }
  check(JSON.parse(chat.linesJson()).length === 3, 'three messages expected in the chat');
  let framesDrawn = 0;
  for (let i = 0; i < 60; i++) {
    draw(engines, 8 + i / 30);
    framesDrawn++;
  }
  for (const k of keys) check(notBackground(engines[k]), `${k}: the frame is only the background`);
  // a text over 2,000 characters throws, and the chat still works after
  let threw = false;
  try { chat.say(true, '가'.repeat(2001), 9.0, undefined); } catch { threw = true; }
  check(threw, 'a text of 2,001 characters did not throw');
  check(JSON.parse(chat.linesJson()).length === 3, 'the refused message changed the chat');
  chat.say(true, '그럼 지금 갈게!', 10.0, undefined);
  swap(10.0);
  check(JSON.parse(chat.linesJson()).length === 4, 'the chat does not take a message after a refusal');
  draw(engines, 10.5);
  check(notBackground(engines.me), 'after the refusal: the frame is only the background');
  // the sample path: lines without `at`, plans(0)
  const sample = new Chat(bundle);
  for (const l of samples[0].lines) sample.say(l.who === 'me', l.text, undefined, undefined);
  const both = sample.plans(0);
  const me = both.takeMe(), other = both.takeOther();
  engines.other.playBlended(other, 0.2); engines.me.playBlended(me, 0.2);
  me.free(); other.free(); both.free();
  check(JSON.parse(sample.linesJson()).length === samples[0].lines.length, 'the sample chat lost lines');
  for (let i = 0; i < 60; i++) draw(engines, i / 30);
  for (const k of keys) check(notBackground(engines[k]), `sample ${k}: the frame is only the background`);
  console.log(`bare api ok: ${framesDrawn} frames, plans ${planMs.map((x) => x.toFixed(1)).join('/')} ms`);
}

// 2. the session with a fake clock: messages, a refused text, a sample, the 30 s re-plan, the autodemo
{
  const spy = { freed: { chat: 0, plans: 0, perf: 0 }, made: { chat: 0, plans: 0, perf: 0 } };
  const wrapPerf = (p) => { spy.made.perf++; return new Proxy(p, { get: (o, n) => n === 'free' ? () => { spy.freed.perf++; o.free(); } : o[n]?.bind?.(o) ?? o[n] }); };
  const makeChat = (atOnce, seed) => {
    const c = Chat.with(bundle, undefined, atOnce, seed);
    spy.made.chat++;
    return {
      say: (...a) => c.say(...a),
      saidLine: (n) => c.saidLine(n),
      saidChars: (n) => c.saidChars(n),
      linesJson: () => c.linesJson(),
      free: () => { spy.freed.chat++; c.free(); },
      plans: (now) => {
        const p = c.plans(now);
        spy.made.plans++;
        return { takeMe: () => wrapPerf(p.takeMe()), takeOther: () => wrapPerf(p.takeOther()), free: () => { spy.freed.plans++; p.free(); } };
      },
    };
  };
  const engines = newEngines();
  const logs = [];
  let fake = 0; // the fake perfNow: 3 ms per call
  const session = new ChatSession({ makeChat, engines, log: (l) => logs.push(l), perfNow: () => (fake += 3) });
  session.newChat(true);
  check(session.now === 0 && session.messages.length === 0, 'a new chat is not empty');
  const tick = (dt) => { session.advance(dt); draw(engines, session.now); session.frameDone(2, dt); };

  for (let i = 0; i < 10; i++) tick(0.1);
  check(Math.abs(session.now - 1.0) < 1e-9, `the clock is ${session.now}`);
  tick(5); // a tab that came back from the background: one step only
  check(Math.abs(session.now - 1.1) < 1e-9, 'the clock jumped');
  check(session.say(false, '  \n ') === null, 'a blank text was sent');
  check(logs.filter((l) => l.startsWith('plan')).length === 1, 'a blank text made plans');

  // typed messages: trimmed, listed, planned (a log line each), the bubble follows the clock
  const planLogs = () => logs.filter((l) => l.startsWith('plan')).length;
  const before = planLogs();
  const ms = session.say(false, '  하이! 오랜만이다.  ');
  check(ms > 0 && planLogs() === before + 1, 'a message did not log one plan line');
  check(session.messages.length === 1 && session.messages[0].text === '하이! 오랜만이다.', 'the text is not trimmed only');
  let said = 0;
  for (let i = 0; i < 80; i++) { tick(0.1); const b = session.bubble(); if (b) { said++; check(b.mine === false && b.text === '하이! 오랜만이다.', 'the bubble shows the wrong line'); } }
  check(said > 0, 'the line was never said');
  session.say(true, '와 진짜 오랜만이야! 잘 지냈어?');
  for (let i = 0; i < 20; i++) tick(0.1);

  // a text over 2,000 characters: an error, nothing changes, the chat goes on
  const n = session.messages.length, plansBefore = planLogs();
  let message = null;
  try { session.say(true, '가'.repeat(2001)); } catch (e) { message = String(e.message ?? e); }
  check(message !== null, 'a text of 2,001 characters did not throw');
  check(!message.includes('가'.repeat(20)), 'the error repeats the typed text');
  check(session.messages.length === n && planLogs() === plansBefore, 'a refused message changed the session');
  check(session.say(false, '응 잘 지냈지. 너는?') > 0 && session.messages.length === n + 1, 'the chat does not go on after an error');
  draw(engines, session.now);
  for (const k of keys) check(notBackground(engines[k]), `${k}: the frame is only the background`);

  // the cut by code points: a chat whose text is shown as it is said never cuts an emoji
  session.newChat(false);
  session.say(true, '😀😀 우와 😀 진짜 대박이다 😀😀😀');
  for (let i = 0; i < 100; i++) {
    tick(0.1);
    const b = session.bubble();
    if (b) check(!/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/.test(b.text), 'the bubble text is cut inside a code point');
  }
  session.newChat(true);

  // a sample starts a new chat (clock back to 0), the old chat and the handles are freed
  const chatsFreed = spy.freed.chat;
  for (let i = 0; i < 10; i++) tick(0.1);
  session.playSample(samples[0]);
  check(session.now === 0 && session.messages.length === samples[0].lines.length, 'a sample did not start a new chat');
  check(spy.freed.chat === chatsFreed + 1, 'the old chat was not freed');
  for (let i = 0; i < 60; i++) tick(0.1);
  for (const k of keys) check(notBackground(engines[k]), `sample ${k}: the frame is only the background`);
  let sampleThrew = false;
  try { session.playSample({ lines: [{ who: 'me', text: '가'.repeat(2001) }] }); } catch { sampleThrew = true; }
  check(sampleThrew && session.messages.length === samples[0].lines.length, 'a refused sample changed the open chat');
  check(spy.freed.chat === chatsFreed + 2, 'a refused sample did not free the chat it began, or freed the open one');

  // the 30 s re-plan: none before 30 s, one at 30 s, again 30 s after
  session.newChat(true);
  logs.length = 0;
  for (let i = 0; i < 299; i++) tick(0.1);
  check(!logs.some((l) => l.includes('re-plan')), 'a re-plan came before 30 s');
  for (let i = 0; i < 3; i++) tick(0.1);
  check(logs.filter((l) => l.includes('re-plan')).length === 1, 'no re-plan at 30 s');
  for (let i = 0; i < 300; i++) tick(0.1);
  check(logs.filter((l) => l.includes('re-plan')).length === 2, 'no second re-plan 30 s later');
  check(logs.some((l) => l.startsWith('frame ')), 'no frame line in the log');

  // the autodemo: the first sample's lines 2 s apart, 35 s of waiting with one re-plan, then "autodemo done"
  session.newChat(true);
  logs.length = 0;
  const demo = new Autodemo(session, samples[0].lines, (l) => logs.push(l));
  const sentAt = [];
  let guard = 0;
  while (!demo.finished && guard++ < 5000) {
    const sent = demo.sent;
    tick(0.1);
    demo.tick();
    if (demo.sent > sent) sentAt.push(session.now);
  }
  check(demo.finished && logs.includes('autodemo done'), 'the autodemo did not finish');
  check(logs.every((l) => !l.includes('failed')), 'the autodemo failed');
  check(sentAt.length === samples[0].lines.length, 'the autodemo did not send every line');
  sentAt.forEach((x, i) => check(Math.abs(x - i * DEMO_GAP) < 0.15, `autodemo line ${i} sent at ${x}`));
  const last = sentAt[sentAt.length - 1];
  check(session.now - last >= DEMO_WAIT && session.now - last < DEMO_WAIT + 0.2, `the autodemo waited ${session.now - last} s`);
  const plansLogged = logs.filter((l) => /^plan .*message/.test(l)).length;
  check(plansLogged === samples[0].lines.length, `${plansLogged} plan lines for ${samples[0].lines.length} messages`);
  check(logs.filter((l) => l.includes('re-plan')).length === 1, 'the autodemo had not exactly one re-plan');
  check(logs.filter((l) => l.startsWith('frame ')).length >= 40, 'too few frame lines');

  // every handle taken from wasm was freed, but the open chat's
  session.dispose();
  check(spy.freed.perf === spy.made.perf, `performances freed ${spy.freed.perf} of ${spy.made.perf}`);
  check(spy.freed.plans === spy.made.plans, `chat plans freed ${spy.freed.plans} of ${spy.made.plans}`);
  check(spy.freed.chat === spy.made.chat, `chats freed ${spy.freed.chat} of ${spy.made.chat}`);
  console.log(`session ok: ${spy.made.plans} plan pairs, ${spy.made.chat} chats, all freed; ${session.status()}`);
  console.log(logs.filter((l) => !l.startsWith('frame ')).slice(-4).join('\n'));
}
console.log('ok');
