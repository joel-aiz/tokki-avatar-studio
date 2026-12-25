// The call sequence of engine/web/main.js, run under Node: a chat acted by two engines (a typed message, a sample, the 30 s
// re-plan, the autodemo with a fake clock), through the same engine/web/session.js the page uses.
// usage: node engine/web/test/example_smoke.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine, Chat, V2Kit, WornBody } = wasm.default ?? wasm;
const { ChatSession, Autodemo, PlanError, COMBOS, DEMO_GAP, DEMO_WAIT, isRefused, inputOutcome } = await import(path.join(here, '../session.js'));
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
let drawMs = 0, drawn = 0; // the time of seek + render of both avatars, only printed
const draw = (engines, t) => {
  const t0 = performance.now();
  for (const k of keys) {
    engines[k].seek(t);
    engines[k].render(W, H);
    check(engines[k].frameLen() === W * H * 4, `${k} t=${t}: frame length ${engines[k].frameLen()}`);
  }
  drawMs += performance.now() - t0;
  drawn++;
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
      interrupt: (now) => c.interrupt(now),
      interruptBlend: () => c.interruptBlend(),
      directPreset: (...a) => c.directPreset(...a),
      release: (...a) => c.release(...a),
      presetsJson: (g) => c.presetsJson(g),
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
  let message = null, refused = null;
  try { session.say(true, '가'.repeat(2001)); } catch (e) { message = String(e.message ?? e); refused = e; }
  check(message !== null, 'a text of 2,001 characters did not throw');
  // the kind decides what the page does with the text: refused keeps it and shows why; an engine failure keeps it and says so;
  // a message taken whose plans failed does not keep it
  check(refused.name === 'Refused' && isRefused(refused), `the refused text threw an error named ${refused.name}`);
  check(inputOutcome(refused).keepText && inputOutcome(refused).text === message, 'a refused text is not kept as it is');
  const failure = Object.assign(new Error('the plan is broken'), { name: 'EngineError' });
  check(!isRefused(failure) && inputOutcome(failure).keepText && inputOutcome(failure).text.startsWith('엔진 오류'), 'an engine error is not told as one');
  check(!inputOutcome(new PlanError(refused)).keepText, 'a message taken but not planned keeps its text');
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

  // a text with a tag: the bubble shows the engine's line (cut by the engine's count), the list shows the text as typed
  const typed = '[공지] 내일 모임 있어';
  session.newChat(false);
  session.say(false, typed);
  const engineText = JSON.parse(session.chat.linesJson())[0].text;
  check(engineText !== typed && engineText.includes('내일 모임 있어') && !engineText.includes('[공지]'), `the engine's line is "${engineText}"`);
  check(session.recent()[0].text === typed, 'the message list does not show the text as typed');
  let longest = '', cuts = 0;
  for (let i = 0; i < 100; i++) {
    tick(0.1);
    const b = session.bubble();
    if (b) {
      check(engineText.startsWith(b.text) && !b.text.includes('['), `the bubble shows "${b.text}", not a cut of "${engineText}"`);
      cuts += b.text.length < [...engineText].length ? 1 : 0;
      if (b.text.length > longest.length) longest = b.text;
    }
  }
  check(longest === engineText && cuts > 0, `the bubble reached "${longest}" with ${cuts} cut frames`);
  session.newChat(true);
  session.say(false, typed);
  for (let i = 0; i < 100 && !session.bubble(); i++) tick(0.1);
  check(session.bubble().text === engineText, 'with the text all at once the bubble is not the engine\'s whole line');
  // the line is looked up once while it is said, not on every frame
  let lookups = 0;
  const linesJson = session.chat.linesJson;
  session.chat.linesJson = () => { lookups++; return linesJson.call(session.chat); };
  for (let i = 0; i < 5; i++) session.bubble();
  session.chat.linesJson = linesJson;
  check(lookups === 0, `${lookups} lookups of the lines for a line already being said`);
  session.newChat(true);

  // a sample starts a new chat (clock back to 0), the old chat and the handles are freed
  const chatsFreed = spy.freed.chat;
  for (let i = 0; i < 10; i++) tick(0.1);
  session.playSample(samples[0]);
  check(session.now === 0 && session.messages.length === samples[0].lines.length, 'a sample did not start a new chat');
  check(spy.freed.chat === chatsFreed + 1, 'the old chat was not freed');
  for (let i = 0; i < 60; i++) tick(0.1);
  for (const k of keys) check(notBackground(engines[k]), `sample ${k}: the frame is only the background`);
  // the same sample again (the replay button): a new chat from 0, the old one freed, the plans taken again
  const plansMade = spy.made.plans;
  for (let i = 0; i < 20; i++) tick(0.1);
  session.playSample(samples[0]);
  check(session.now === 0 && session.messages.length === samples[0].lines.length && spy.freed.chat === chatsFreed + 2, 'the replay did not start a new chat');
  check(spy.made.plans === plansMade + 1, 'the replay did not plan once');
  for (let i = 0; i < 30; i++) tick(0.1);
  for (const k of keys) check(notBackground(engines[k]), `replay ${k}: the frame is only the background`);
  let sampleThrew = false;
  try { session.playSample({ lines: [{ who: 'me', text: '가'.repeat(2001) }] }); } catch { sampleThrew = true; }
  check(sampleThrew && session.messages.length === samples[0].lines.length, 'a refused sample changed the open chat');
  check(spy.freed.chat === chatsFreed + 3, 'a refused sample did not free the chat it began, or freed the open one');

  // 「중단」: the message being said is cut off and those waiting are not acted; both avatars go over to waiting
  session.newChat(false);
  for (let i = 0; i < 10; i++) tick(0.1);
  session.say(true, '안녕! 오늘 정말 기분 좋아. 날씨도 좋고 시험도 끝났어. 같이 놀러 가자!');
  session.say(false, '좋아!');
  let spoke = false;
  for (let i = 0; i < 25 && !spoke; i++) { tick(0.1); spoke = session.bubble() !== null; }
  check(spoke, 'the message was not said before the interrupt');
  const plansBeforeCut = spy.made.plans, listed = session.messages.length;
  check(session.interrupt() === true, 'a chat being acted was not interrupted');
  check(spy.made.plans === plansBeforeCut + 1, 'the interrupt did not plan once');
  check(session.bubble() === null, 'a line is still said after the interrupt');
  check(session.messages.length === listed, 'the interrupt changed the message list');
  check(logs.some((l) => l.includes('(interrupt,')), 'the interrupt logged no plan line');
  for (let i = 0; i < 20; i++) { tick(0.1); check(session.bubble() === null, 'a line is said while the avatars wait'); }
  for (const k of keys) check(notBackground(engines[k]), `after the interrupt ${k}: the frame is only the background`);
  check(session.interrupt() === false && spy.made.plans === plansBeforeCut + 1, 'an interrupt while waiting planned again');
  // 「지시」: an event preset, held till it is released, planned once each; a release when nothing is held does nothing
  check(session.presets().includes('event_typing'), 'no event presets');
  const plansBeforeDirect = spy.made.plans;
  check(session.direct(false, 'event_typing') === true && spy.made.plans === plansBeforeDirect + 1, 'the direction was not planned');
  for (let i = 0; i < 10; i++) tick(0.1);
  check(session.direct(false, null) === true && spy.made.plans === plansBeforeDirect + 2, 'the release was not planned');
  check(session.direct(false, null) === false && spy.made.plans === plansBeforeDirect + 2, 'a release of nothing planned again');
  check(session.say(false, '다시 안녕!') > 0, 'the chat does not go on after an interrupt');
  let again = false;
  for (let i = 0; i < 40 && !again; i++) { tick(0.1); again = session.bubble()?.text === '다시 안녕!'; }
  check(again, 'the message after the interrupt was never said');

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

// 3. failures inside a re-plan: the page goes on, the avatars stay on one plan together, every handle is freed once
{
  const st = { made: { perf: 0, plans: 0, chat: 0 }, freed: { perf: 0, plans: 0, chat: 0 }, plansFaults: 0, takeMeFaults: 0, takeOtherFaults: 0, blend: { other: [], me: [] }, calls: { other: [], me: [] }, stops: { other: 0, me: 0 } };
  const freedOnce = new Set();
  const once = (o, what) => { if (freedOnce.has(o)) fail(`${what} freed twice`); freedOnce.add(o); };
  const wrapPerf = (p) => { st.made.perf++; const proxy = new Proxy(p, { get: (o, n) => n === 'free' ? () => { once(proxy, 'a performance'); st.freed.perf++; o.free(); } : (typeof o[n] === 'function' ? o[n].bind(o) : o[n]) }); return proxy; };
  const makeChat = (atOnce, seed) => {
    const c = Chat.with(bundle, undefined, atOnce, seed);
    st.made.chat++;
    return {
      say: (...a) => c.say(...a), saidLine: (n) => c.saidLine(n), saidChars: (n) => c.saidChars(n), linesJson: () => c.linesJson(),
      free: () => { st.freed.chat++; c.free(); },
      plans: (now) => {
        if (st.plansFaults > 0) { st.plansFaults--; throw new Error('plans fault'); }
        const p = c.plans(now);
        st.made.plans++;
        const handles = { free: () => { once(handles, 'chat plans'); st.freed.plans++; p.free(); },
          takeMe: () => { if (st.takeMeFaults > 0) { st.takeMeFaults--; throw new Error('takeMe fault'); } return wrapPerf(p.takeMe()); },
          takeOther: () => { if (st.takeOtherFaults > 0) { st.takeOtherFaults--; throw new Error('takeOther fault'); } return wrapPerf(p.takeOther()); } };
        return handles;
      },
    };
  };
  const real = newEngines();
  const engines = Object.fromEntries(keys.map((k) => [k, new Proxy(real[k], { get: (o, n) => {
    if (n === 'playBlended') return (p, b) => { st.calls[k].push(p); if (st.blend[k].shift()) throw new Error(`${k} blend fault`); return o.playBlended(p, b); };
    if (n === 'stop') return () => { st.stops[k]++; return o.stop(); };
    return typeof o[n] === 'function' ? o[n].bind(o) : o[n];
  } })]));
  const logs = [], errors = [];
  const session = new ChatSession({ makeChat, engines, log: (l) => logs.push(l), onError: (e) => errors.push(String(e.message ?? e)) });
  const tick = (dt) => { session.advance(dt); draw(engines, session.now); session.frameDone(2, dt); };
  const balanced = (what) => {
    check(st.made.plans === st.freed.plans, `${what}: chat plans made ${st.made.plans}, freed ${st.freed.plans}`);
    check(st.made.perf - st.freed.perf === (session.current ? 2 : 0), `${what}: performances made ${st.made.perf}, freed ${st.freed.perf}, kept ${session.current ? 2 : 0}`);
  };
  const refusedWith = (what, run, part) => {
    try { run(); } catch (e) { check(String(e.message).includes(part), `${what}: wrong error ${e.message}`); return e; }
    fail(`${what} did not throw`);
  };

  // no plans yet (the first plans of a new chat) and the second engine refuses: the first is stopped, the chat stands
  st.blend.me = [true];
  const first = refusedWith('first plans', () => session.newChat(true), 'me blend fault');
  check(first.stood && session.chat && session.current === null, 'the new chat does not stand after failed first plans');
  check(st.stops.other === 1, 'the first engine was not stopped when there was no plan to go back to');
  balanced('first plans');
  session.newChat(true); // now it works
  check(session.current !== null, 'no plans after a retry');
  balanced('retry');
  for (let i = 0; i < 5; i++) tick(0.1);

  // the 30 s re-plan fails once: the frames go on, one error is told, no retry before 30 s more, then it plans again
  st.plansFaults = 1;
  logs.length = 0;
  const nowStart = session.now;
  for (let i = 0; i < 305; i++) tick(0.1);
  check(errors.length === 1 && errors[0] === 'plans fault', `the re-plan error was told ${errors.length} times`);
  check(session.now - nowStart > 30, 'the frames stopped after the failed re-plan');
  check(logs.some((l) => l.startsWith('re-plan failed')), 'the failed re-plan is not logged');
  for (let i = 0; i < 280; i++) tick(0.1);
  check(errors.length === 1 && !logs.some((l) => l.includes('(re-plan,')), 'a re-plan was tried before 30 s more');
  for (let i = 0; i < 40; i++) tick(0.1);
  check(errors.length === 1 && logs.some((l) => l.includes('(re-plan,')), 'the next re-plan did not come');
  balanced('re-plan');

  // a message whose plans fail: it is in the chat (PlanError, stood), the next message works
  st.takeOtherFaults = 1;
  const lines0 = JSON.parse(session.chat.linesJson()).length;
  const e1 = refusedWith('takeOther', () => session.say(true, '안녕! 오늘 기분 좋아.'), 'takeOther fault');
  check(e1.stood && session.messages.length === 1 && JSON.parse(session.chat.linesJson()).length === lines0 + 1, 'the message is not kept after failed plans');
  balanced('takeOther');
  st.takeMeFaults = 1;
  refusedWith('takeMe', () => session.say(false, '나도 좋아!'), 'takeMe fault');
  balanced('takeMe');
  st.plansFaults = 1;
  refusedWith('plans', () => session.say(false, '같이 놀자.'), 'plans fault');
  balanced('plans');

  // the first swap fails: nothing moved, the plans in the session are the old ones
  let cur = session.current;
  const callsMe = st.calls.me.length;
  st.blend.other = [true];
  refusedWith('first swap', () => session.say(true, '그럼 지금 갈게!'), 'other blend fault');
  check(session.current === cur && st.calls.me.length === callsMe, 'the first swap failed but the session moved on');
  balanced('first swap');

  // the second swap fails: the first engine goes back to the plan it had
  st.blend.me = [true];
  refusedWith('second swap', () => session.say(true, '어디서 만날까?'), 'me blend fault');
  check(session.current === cur && st.calls.other[st.calls.other.length - 1] === cur.other, 'the first engine was not put back on its previous plan');
  balanced('second swap');

  // the way back fails too: the first error is the one told, the failure of the way back is logged
  st.blend.me = [true];
  st.blend.other = [false, true];
  logs.length = 0;
  refusedWith('rollback', () => session.say(false, '역 앞에서 보자.'), 'me blend fault');
  check(logs.some((l) => l.startsWith('rollback failed')), 'a failed way back is not logged');
  check(session.current === cur, 'the session moved on after a failed way back');
  balanced('rollback');

  // a sample whose plans fail: the new chat stands with the sample's lines
  st.plansFaults = 1;
  const sampleError = refusedWith('sample plans', () => session.playSample(samples[0]), 'plans fault');
  check(sampleError.stood && session.messages.length === samples[0].lines.length && session.now === 0, 'the sample chat does not stand');
  balanced('sample plans');
  check(session.say(true, '다시 보내 볼게.') > 0, 'the chat does not go on after failed plans');
  cur = session.current;
  balanced('after');

  session.dispose();
  check(st.freed.perf === st.made.perf && st.freed.plans === st.made.plans && st.freed.chat === st.made.chat, `at the end: made ${JSON.stringify(st.made)}, freed ${JSON.stringify(st.freed)}`);
  console.log(`failure paths ok: made ${JSON.stringify(st.made)}, all freed once`);
}
// 4. 「모션 그대로」: a fixed motion of the bundle played as it is by one avatar, then back to waiting on the chat's plan
{
  const engines = newEngines();
  const names = JSON.parse(engines.me.motionNamesJson());
  check(names.includes('smile') && names.includes('cry') && names.includes('angry'), `the bundle's motions are ${names}`);
  check(engines.me.motionDuration('nope') === -1, 'an unknown motion has a length');
  let threw = null;
  try { engines.me.playMotion('nope', 0, 0.2); } catch (e) { threw = e; }
  check(threw && threw.name === 'Refused', 'an unknown motion did not throw Refused');
  const logs = [];
  const session = new ChatSession({ makeChat: (atOnce, seed) => Chat.with(bundle, undefined, atOnce, seed), engines, log: (l) => logs.push(l) });
  session.newChat(true);
  const tick = (dt) => { session.advance(dt); draw(engines, session.now); session.frameDone(2, dt); };
  for (let i = 0; i < 10; i++) tick(0.1);
  check(session.fixedMotions().includes('smile'), 'the session lists no fixed motion');
  const len = session.playFixed(true, 'smile');
  check(Math.abs(len - engines.me.motionDuration('smile')) < 1e-9 && len > 0, `the motion lasts ${len} s`);
  check(engines.me.playing() && session.fixed?.key === 'me', 'the motion is not playing');
  // the 30 s re-plan does not cut the motion of the avatar playing it (it is made to fall in the motion)
  session.lastPlanAt = session.now - 29.5;
  let cutShort = false;
  for (let t = 0; t < len - 0.15; t += 0.1) { tick(0.1); if (session.fixed === null) cutShort = true; }
  check(!cutShort && session.fixed?.key === 'me', 'the motion ended before its length');
  check(logs.some((l) => l.includes('(re-plan,')) && !logs.some((l) => l.startsWith('fixed motion cut')), 'no re-plan fell in the motion, or it cut it');
  for (let i = 0; i < 5; i++) tick(0.1);
  check(session.fixed === null && engines.me.playing(), 'after the motion the avatar is not back on a plan');
  check(logs.some((l) => l.startsWith('fixed motion smile')) && logs.some((l) => l.startsWith('fixed motion done')), 'the motion is not logged');
  check(notBackground(engines.me), 'after the motion: the frame is only the background');
  // a message while a motion plays: the acting takes over (never both at once)
  session.playFixed(false, 'cry');
  tick(0.1);
  session.say(false, '안녕!');
  check(session.fixed === null, 'a message did not end the fixed motion');
  let unknown = null;
  try { session.playFixed(true, 'nope'); } catch (e) { unknown = e; }
  check(unknown && isRefused(unknown) && session.fixed === null, 'an unknown motion changed the session');
  session.dispose();
  console.log(`fixed motion ok: smile ${len.toFixed(2)} s, then waiting`);
}

// an outfit of parts v2 worn: the chat acts on it, its motions are the fixed ones, and its own clothes come back
{
  const engines = newEngines();
  const session = new ChatSession({ makeChat: (atOnce, seed) => Chat.with(bundle, undefined, atOnce, seed), engines });
  const tick = (dt) => { session.advance(dt); draw(engines, session.now); };
  session.newChat(true);
  tick(0.1);
  const own = Buffer.from(engines.me.frameCopy()), names = session.fixedMotions();
  let threw = null;
  try { new WornBody(new TextEncoder().encode('{}')); } catch (e) { threw = e; }
  check(threw, 'a broken outfit was taken');
  const v2 = (f) => fs.readFileSync(path.join(out, 'worn/v2', f));
  const live = WornBody.wearing(new V2Kit(v2('kit.json')), ['top/top001', 'bottom/bottom001'].map((i) => v2(`items/${i}.json`).toString()));
  const body = new WornBody(fs.readFileSync(path.join(out, 'worn/outfits/shirt.json')));
  session.wear(true, live);
  live.free();
  draw(engines, session.now);
  const bent = Buffer.from(engines.me.frameCopy());
  session.wear(true, body);
  body.free();
  draw(engines, session.now);
  const baked = engines.me.frameCopy();
  check(!own.equals(bent), 'the items the engine bends are not drawn');
  check(bent.reduce((n, v, i) => n + (Math.abs(v - baked[i]) > 24), 0) < bent.length * 0.002, 'the items the engine bends are not as the baked outfit');
  check(session.fixedMotions().includes('st_wave') && !session.fixedMotions(false).includes('st_wave'), 'the outfit\'s motions are not the avatar\'s');
  draw(engines, session.now);
  check(!own.equals(Buffer.from(engines.me.frameCopy())), 'the outfit is not drawn');
  session.say(true, '안녕! 반가워!');
  for (let i = 0; i < 60; i++) tick(1 / 30);
  const len = session.playFixed(true, 'auto_think');
  for (let t = 0; session.fixed && t < len + 1.5; t += 1 / 30) tick(1 / 30);
  check(session.fixed === null && engines.me.playing(), 'after the outfit\'s motion the avatar is not back on a plan');
  session.wear(true, null);
  check(JSON.stringify(session.fixedMotions()) === JSON.stringify(names), 'its own clothes did not come back');
  tick(1 / 30);
  session.dispose();
  console.log('worn outfit ok');
}
console.log(`frame time: ${(drawMs / drawn).toFixed(1)} ms mean for seek + render of both avatars (${drawn} frames, ${W}x${H}; printed, never checked)`);
console.log('ok');
