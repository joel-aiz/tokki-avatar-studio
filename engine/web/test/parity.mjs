// The web build draws what the Mac's build draws: each test pose against engine/fixtures/out/native (written by
// the core's render test). usage: node engine/web/test/parity.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine, Performance } = wasm.default ?? wasm;

const builder = new BundleBuilder();
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
// (without the bending hairs, as the Mac's pictures are drawn: core/tests/common bundle_files)
for (const f of walk(path.join(out, 'bundle')).filter((f) => !f.startsWith(path.join(out, 'bundle', 'hair') + path.sep))) builder.addFile(path.relative(path.join(out, 'bundle'), f).split(path.sep).join('/'), fs.readFileSync(f));
const bundle = builder.build();
const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
let worst = 0;
let checked = 0;
if (Object.keys(poses).length === 0) { console.error('poses.json has no poses'); process.exit(1); }
for (const id of ['basic', 'coat']) {
  const combo = JSON.parse(fs.readFileSync(path.join(out, 'combos', `${id}.json`), 'utf8'));
  for (const [name, pose] of Object.entries(poses)) {
    const engine = new AvatarEngine(bundle, JSON.stringify(combo.selection));
    for (const [k, v] of Object.entries(pose.face || {})) engine.setChannel(k, v);
    for (const [k, v] of Object.entries(pose.feel || {})) engine.setFeeling(k, v);
    if (pose.look) engine.setLook(pose.look.x || 0, pose.look.y || 0, pose.look.head || 0);
    for (const [s, a] of Object.entries(pose.arms || {})) engine.setArm(s === 'L', a[1]);
    for (const [s, l] of Object.entries(pose.legs || {})) engine.setLeg(s === 'L', l[0], l[1]);
    engine.snap();
    engine.render(545, 763);
    const got = engine.frameCopy();
    const want = fs.readFileSync(path.join(out, 'native', `${id}__${name}.rgba`));
    if (got.length !== want.length) { console.error(`${id}__${name}: the web frame is ${got.length} bytes, the Mac's is ${want.length}`); process.exit(1); }
    let differ = 0;
    for (let k = 0; k < want.length; k += 4) {
      const d = Math.max(Math.abs(got[k] - want[k]), Math.abs(got[k + 1] - want[k + 1]), Math.abs(got[k + 2] - want[k + 2]));
      if (d > 2) differ++;
    }
    worst = Math.max(worst, differ / (want.length / 4));
    checked++;
  }
}

// a broken plan throws; a good one tells its lines
let threw = false;
try { new Performance(new TextEncoder().encode('{ broken')); } catch { threw = true; }
if (!threw) { console.error('a broken plan did not throw'); process.exit(1); }
const first = new Performance(fs.readFileSync(path.join(out, 'performances', 'greeting__me.json')));
const firstLines = JSON.parse(first.linesJson());
if (!(first.duration > 1) || firstLines.length === 0 || first.saidLine(firstLines[0].start) !== 0 || first.saidLine(-5) !== -1) {
  console.error('the plan does not tell its lines'); process.exit(1);
}
// acting: the picked frames of the performances, seeked and drawn, against the Mac's
const index = JSON.parse(fs.readFileSync(path.join(out, 'performances', 'index.json'), 'utf8'));
const picks = JSON.parse(fs.readFileSync(path.join(out, 'acting', 'picks.json'), 'utf8'));
if (picks.length === 0) { console.error('picks.json has no picks'); process.exit(1); }
let actingChecked = 0;
for (const pick of picks) {
  const name = `acting__${pick.sample}__${pick.who}__${pick.frame}`;
  const selection = JSON.parse(fs.readFileSync(path.join(out, 'combos', `${pick.combo}.json`), 'utf8')).selection;
  if (JSON.stringify(selection) !== JSON.stringify(index.combos[pick.who])) console.warn(`${name}: the pick's combo ${pick.combo} differs from index.combos.${pick.who}`);
  const engine = new AvatarEngine(bundle, JSON.stringify(selection));
  engine.play(new Performance(fs.readFileSync(path.join(out, 'performances', `${pick.sample}__${pick.who}.json`))));
  engine.seek(pick.frame / 30);
  engine.render(545, 763);
  const got = engine.frameCopy();
  const want = fs.readFileSync(path.join(out, 'native', `${name}.rgba`));
  if (got.length !== want.length) { console.error(`${name}: the web frame is ${got.length} bytes, the Mac's is ${want.length}`); process.exit(1); }
  let differ = 0;
  for (let k = 0; k < want.length; k += 4) {
    const d = Math.max(Math.abs(got[k] - want[k]), Math.abs(got[k + 1] - want[k + 1]), Math.abs(got[k + 2] - want[k + 2]));
    if (d > 2) differ++;
  }
  worst = Math.max(worst, differ / (want.length / 4));
  actingChecked++;
}
console.log('worst', worst, 'poses checked', checked, 'acting checked', actingChecked);
if (!Number.isFinite(worst) || worst > 0.0005) { console.error('the web build draws otherwise'); process.exit(1); }

// planning: the chats the Mac's build planned (core test native_plans, out/native/plan__<id>__<who>.json) planned again
// through the web build's Chat. Structure equal exactly, every number within 1e-9; how many differ at all is printed.
const { Chat } = wasm.default ?? wasm;
const TOLERANCE = 1e-9;
const planned = JSON.parse(fs.readFileSync(path.join(out, 'native', 'plan_chats.json'), 'utf8'));
if (planned.chats.length < 33) { console.error(`plan_chats.json has ${planned.chats.length} chats`); process.exit(1); }
const count = { numbers: 0, differing: 0, largest: 0, largestAt: '' };
/** The first place two plan JSONs differ in structure (a key, a length, a type, a string), else null; numbers are counted. */
function compare(a, b, where) {
  if (typeof a === 'number' && typeof b === 'number') {
    count.numbers++;
    const d = Math.abs(a - b);
    if (d > 0) count.differing++;
    if (d > count.largest) { count.largest = d; count.largestAt = where; }
    return d > TOLERANCE ? `${where}: ${a} / ${b} (differ by ${d})` : null;
  }
  if (Array.isArray(a) !== Array.isArray(b) || typeof a !== typeof b || (a === null) !== (b === null)) return `${where}: not the same kind of value`;
  if (Array.isArray(a)) {
    if (a.length !== b.length) return `${where}: ${a.length} / ${b.length} items`;
    for (let k = 0; k < a.length; k++) { const d = compare(a[k], b[k], `${where}[${k}]`); if (d) return d; }
    return null;
  }
  if (a !== null && typeof a === 'object') {
    const ka = Object.keys(a), kb = Object.keys(b);
    if (ka.join('\u0000') !== kb.join('\u0000')) {
      const only = ka.filter((k) => !kb.includes(k)).map((k) => `${k} (web only)`).concat(kb.filter((k) => !ka.includes(k)).map((k) => `${k} (Mac only)`));
      return `${where}: keys differ${only.length ? ': ' + only.join(', ') : ' in order'}`;
    }
    for (const k of ka) { const d = compare(a[k], b[k], `${where}.${k}`); if (d) return d; }
    return null;
  }
  return a === b ? null : `${where}: ${JSON.stringify(a)} / ${JSON.stringify(b)}`;
}
const structural = [];
let plansChecked = 0;
for (const entry of planned.chats) {
  const file = JSON.parse(fs.readFileSync(path.join(out, 'planner', 'chats', `${entry.id}.json`), 'utf8'));
  const chat = Chat.with(bundle, entry.rate ?? undefined, entry.atOnce, planned.seed);
  // (as engine/core/tests/native_plans.rs: a direction is directed, a wait left out)
  for (const line of file.chat.lines.filter((l) => !('wait' in l))) {
    if ('direct' in line) {
      chat.direct(line.who === 'me', JSON.stringify(line.direct), undefined);
      continue;
    }
    const labels = {};
    for (const key of ['emotion', 'intensity', 'beats', 'hidden', 'reaction']) if (key in line) labels[key] = line[key];
    chat.say(line.who === 'me', line.text, undefined, Object.keys(labels).length ? JSON.stringify(labels) : undefined);
  }
  const both = chat.plans(planned.now);
  for (const [who, plan] of [['me', both.takeMe()], ['other', both.takeOther()]]) {
    const mac = JSON.parse(fs.readFileSync(path.join(out, 'native', `plan__${entry.id}__${who}.json`), 'utf8'));
    const difference = compare(JSON.parse(plan.toJson()), mac, '$');
    if (difference) structural.push(`${entry.id} (${who}): ${difference}`);
    plansChecked++;
  }
}
console.log(`plans checked ${plansChecked} (${planned.chats.length} chats); numbers compared ${count.numbers}; differing at all ${count.differing}; largest difference ${count.largest}${count.largest ? ' at ' + count.largestAt : ''}`);
// the chat's own API: numbers, lines, said, refusals that do not echo the text, a blended swap
{
  // (what is thrown is an Error named by its kind: "Refused" for what the page gave and the engine did not take,
  // "EngineError" for everything else)
  const refuse = (what, run, secret, name = 'Refused') => {
    try { run(); } catch (e) {
      if (secret && String(e.message ?? e).includes(secret)) { console.error(`${what}: the error repeats what was written`); process.exit(1); }
      if (!(e instanceof Error) || e.name !== name || !e.message) { console.error(`${what}: thrown ${e && e.name} (${e && e.message}), not an Error named ${name}`); process.exit(1); }
      return;
    }
    console.error(`${what} was not refused`); process.exit(1);
  };
  const secret = '비밀스러운말';
  const chat = new Chat(bundle);
  const first = chat.say(true, '안녕! 오늘 정말 기분 좋아.', 1.0, undefined);
  const second = chat.say(false, '나도 좋아! 같이 놀자.', 4.0, JSON.stringify({ emotion: 'joy', intensity: 0.8 }));
  const lines = JSON.parse(chat.linesJson());
  if (first !== 0 || second !== 1 || lines.length !== 2 || lines[0].mine !== true || lines[1].mine !== false || lines[0].number !== 0) { console.error('the chat tells wrong lines'); process.exit(1); }
  if (chat.saidLine(lines[0].start - 0.5) !== -1 || chat.saidLine(lines[1].start + 0.01) !== 1 || !(chat.saidChars(lines[1].end - 0.01) > 0)) { console.error('the chat says wrong lines'); process.exit(1); }
  refuse('a text too long', () => chat.say(true, '가'.repeat(2001), 5.0, undefined));
  refuse('bad labels', () => chat.say(true, secret, 5.0, `{ broken ${secret}`), secret);
  refuse('unknown labels', () => chat.say(true, secret, 5.0, `{"${secret}": 1}`), secret);
  refuse('an unknown emotion', () => chat.say(true, secret, 5.0, `{"emotion": "${secret}"}`), secret);
  refuse('a NaN time', () => chat.say(true, secret, NaN, undefined), secret);
  refuse('a time before the one before', () => chat.say(true, secret, 1.0, undefined), secret);
  refuse('a rate of 0', () => Chat.with(bundle, 0, true, 1));
  for (const seed of [1.5, -1, 2 ** 53 + 2, NaN, Infinity]) refuse(`seed ${seed}`, () => Chat.with(bundle, undefined, true, seed));
  Chat.with(bundle, 5, false, 2 ** 53);
  refuse('plans at a time that is none', () => chat.plans(NaN));
  refuse('a plan taken twice', () => { const p = chat.plans(4.5); p.takeMe(); p.takeMe(); }, undefined, 'EngineError');
  refuse('a plan that is no plan', () => new Performance(new TextEncoder().encode('{ not a plan')), undefined, 'EngineError');
  {
    const index = JSON.parse(fs.readFileSync(path.join(out, 'performances', 'index.json'), 'utf8'));
    const avatar = new AvatarEngine(bundle, JSON.stringify(index.combos.me));
    refuse('a channel the face has not', () => avatar.setChannel('no_such_channel', 1), undefined, 'EngineError');
    avatar.play(chat.plans(4.5).takeMe());
    for (const blend of [NaN, -1, 10.5]) refuse(`a blend of ${blend}`, () => avatar.playBlended(chat.plans(4.5).takeMe(), blend));
    refuse('a selection that is not JSON', () => new AvatarEngine(bundle, '{ broken'), undefined, 'EngineError');
  }
  if (JSON.parse(chat.linesJson()).length !== 2) { console.error('a refused message changed the chat'); process.exit(1); }
  const combos = JSON.parse(fs.readFileSync(path.join(out, 'performances', 'index.json'), 'utf8')).combos;
  const engine = new AvatarEngine(bundle, JSON.stringify(combos.me));
  const both = chat.plans(4.5);
  engine.playBlended(both.takeMe(), 0);
  engine.seek(6.0);
  chat.say(true, '그럼 지금 갈게!', 6.0, undefined);
  engine.playBlended(chat.plans(6.0).takeMe(), 0.4);
  engine.seek(6.2);
  engine.render(100, 140);
  const px = engine.frameCopy();
  if (!px.some((v, k) => k > 3 && v !== px[k % 4])) { console.error('the blended frame is only the background'); process.exit(1); }
  refuse('a blend of NaN', () => engine.playBlended(chat.plans(6.0).takeMe(), NaN));
  console.log('chat api ok');
}
if (structural.length) { for (const s of structural) console.error(`the plans differ: ${s}`); process.exit(1); }
