'use strict';
// npm test (node --test test/*.test.js): the sign-in flow of gate.js, with fakes that record their calls in order (no Electron, no auth.js).
const test = require('node:test');
const assert = require('node:assert/strict');

const { createGate } = require('../gate');

const EMAIL = 'joel@example.com';
const TOKEN = 'rt-SECRET-refresh-token';
const CONFIG = { clientId: 'id', clientSecret: 'secret', domains: ['example.com'] };
const VERIFIED_AT = 1700000000000;
const CONFIG_MESSAGE = '로그인 설정을 읽지 못했습니다';
const UNKNOWN_MESSAGE = '로그인을 확인하지 못했습니다';
// What an error carries that must never reach the log or the window: an email, a token and a path.
const LEAKY = `boom ${EMAIL} ${TOKEN} /Users/joel/Library/Application Support/Avatar Studio/login.bin`;

/** The error `loginWithBrowser` rejects with (auth.js's AuthError has this name and a `code`). */
class FakeAuthError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'AuthError';
    this.code = code;
  }
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const tick = () => new Promise((resolve) => setImmediate(resolve));

/** Whether `promise` settles within 50 ms (a call that should be ignored returns at once; a test must not hang when it is not). */
async function settlesSoon(promise) {
  let timer;
  const late = new Promise((resolve) => {
    timer = setTimeout(() => resolve(false), 50);
  });
  const settled = promise.then(() => true, () => true);
  const result = await Promise.race([settled, late]);
  clearTimeout(timer);
  return result;
}

/**
 * A gate on fakes. Every fake records `[name, ...args]` in `calls` (in order) and then runs `behavior[name]`, which a
 * test can replace before it calls the gate. `logs` has the lines the gate logged.
 */
function setup({ required = true } = {}) {
  const calls = [];
  const logs = [];
  const behavior = {
    loadConfig: () => CONFIG,
    check: async () => ({ state: 'ok', email: EMAIL }),
    loginWithBrowser: async () => ({ refreshToken: TOKEN, email: EMAIL, verifiedAt: VERIFIED_AT }),
    'store.save': () => {},
    'store.clear': () => {},
    startServer: async () => {},
    stopServer: async () => {},
    restartServer: async () => {},
    'show.starting': () => {},
    'show.login': () => {},
    'show.stopped': () => {},
    log: () => {},
  };
  const spy = (name) => (...args) => {
    calls.push([name, ...args]);
    return behavior[name](...args);
  };
  const gate = createGate({
    required,
    loadConfig: spy('loadConfig'),
    store: { save: spy('store.save'), clear: spy('store.clear') },
    check: spy('check'),
    loginWithBrowser: spy('loginWithBrowser'),
    startServer: spy('startServer'),
    stopServer: spy('stopServer'),
    restartServer: spy('restartServer'),
    show: { starting: spy('show.starting'), login: spy('show.login'), stopped: spy('show.stopped') },
    log: (line) => {
      logs.push(line);
      behavior.log(line);
    },
  });
  return {
    gate,
    calls,
    logs,
    behavior,
    names: () => calls.map(([name]) => name),
    of: (name) => calls.filter(([called]) => called === name),
  };
}

test('gate.js loads neither auth.js nor Electron', () => {
  const loaded = Object.keys(require.cache);
  assert.ok(loaded.some((file) => /[\\/]gate\.js$/.test(file)), 'gate.js is loaded');
  assert.ok(!loaded.some((file) => /[\\/]auth\.js$/.test(file)), 'auth.js is not loaded');
  assert.ok(!loaded.some((file) => /node_modules[\\/]electron[\\/]/.test(file)), 'electron is not loaded');
});

test('createGate: `required` has to be true or false (a missing value must not skip the sign-in)', () => {
  for (const required of [undefined, null, 0, 1, 'false', '']) {
    assert.throws(() => createGate({ required }), TypeError, `required ${String(required)}`);
  }
});

test('begin, sign-in not required: starts the server and does nothing else', async () => {
  const t = setup({ required: false });
  await t.gate.begin();
  assert.deepEqual(t.calls, [['startServer']]);
  assert.deepEqual(t.logs, []);
});

test('begin, required: a good saved sign-in starts the server, after the check', async () => {
  const t = setup();
  await t.gate.begin();
  assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'startServer']);
  assert.deepEqual(t.of('check'), [['check', CONFIG]]);
  assert.deepEqual(t.logs, ['gate: begin ok']);
});

test('begin, required: a sign-in that is missing or refused shows the login page and never starts the server', async () => {
  for (const reason of ['none', 'rejected', 'domain', 'claims']) {
    const t = setup();
    t.behavior.check = async () => ({ state: 'login', reason });
    await t.gate.begin();
    assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'show.login'], reason);
    assert.deepEqual(t.of('show.login'), [['show.login', { reason }]], reason);
    assert.deepEqual(t.logs, ['gate: begin login'], reason);
  }
});

test('begin, required: offline shows the login page with offline and never starts the server', async () => {
  const t = setup();
  t.behavior.check = async () => ({ state: 'offline' });
  await t.gate.begin();
  assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'show.login']);
  assert.deepEqual(t.of('show.login'), [['show.login', { offline: true }]]);
  assert.deepEqual(t.logs, ['gate: begin offline']);
});

test('begin, required: settings that cannot be read stop the app before any check or server', async () => {
  for (const error of [new FakeAuthError('config', LEAKY), new TypeError(LEAKY)]) {
    const t = setup();
    t.behavior.loadConfig = () => {
      throw error;
    };
    await t.gate.begin();
    assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'show.stopped']);
    assert.deepEqual(t.of('show.stopped'), [['show.stopped', CONFIG_MESSAGE]]);
    assert.deepEqual(t.logs, ['gate: begin failed']);
  }
});

test('begin: a second call while one runs is ignored (one check, one start)', async () => {
  const t = setup();
  const check = deferred();
  t.behavior.check = () => check.promise;
  const first = t.gate.begin();
  assert.ok(await settlesSoon(t.gate.begin()), 'the second begin returns at once');
  await tick();
  assert.equal(t.of('check').length, 1);
  assert.equal(t.of('show.starting').length, 1);
  assert.equal(t.of('startServer').length, 0);
  check.resolve({ state: 'ok', email: EMAIL });
  await first;
  assert.equal(t.of('check').length, 1);
  assert.equal(t.of('startServer').length, 1);
  // Done: the next begin runs again.
  await t.gate.begin();
  assert.equal(t.of('check').length, 2);
});

test('begin: an unexpected error or an unknown answer from the check stops the app and never starts the server', async () => {
  const answers = [
    () => Promise.reject(new Error(LEAKY)),
    () => {
      throw new TypeError(LEAKY);
    },
    () => Promise.reject(new FakeAuthError('network', LEAKY)),
    async () => ({ state: 'surprise' }),
    async () => undefined,
  ];
  for (const answer of answers) {
    const t = setup();
    t.behavior.check = answer;
    await assert.doesNotReject(t.gate.begin());
    assert.equal(t.of('startServer').length, 0);
    assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]]);
    assert.deepEqual(t.logs, ['gate: begin failed']);
    // Not stuck: the begin that follows runs.
    t.behavior.check = async () => ({ state: 'ok', email: EMAIL });
    await t.gate.begin();
    assert.equal(t.of('startServer').length, 1);
  }
});

test('login: a good sign-in is saved with exactly the three fields, then the server starts', async () => {
  const t = setup();
  await t.gate.login();
  assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'store.save', 'show.starting', 'startServer']);
  assert.deepEqual(t.of('loginWithBrowser'), [['loginWithBrowser', CONFIG]]);
  assert.deepEqual(t.of('store.save'), [
    ['store.save', { refreshToken: TOKEN, email: EMAIL, lastVerifiedAt: VERIFIED_AT }],
  ]);
  assert.deepEqual(t.logs, ['gate: login ok']);
});

test('login: a refused or abandoned sign-in shows the login page with the code and never saves or starts the server', async () => {
  for (const code of ['denied', 'timeout', 'rejected', 'network', 'claims', 'domain']) {
    const t = setup();
    t.behavior.loginWithBrowser = async () => {
      throw new FakeAuthError(code, LEAKY);
    };
    await t.gate.login();
    assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'show.login'], code);
    assert.deepEqual(t.of('show.login'), [['show.login', { error: code }]], code);
    assert.deepEqual(t.logs, [`gate: login failed ${code}`], code);
  }
});

test('login: a second call while the browser sign-in runs is ignored (one browser sign-in)', async () => {
  const t = setup();
  const browser = deferred();
  t.behavior.loginWithBrowser = () => browser.promise;
  const first = t.gate.login();
  assert.ok(await settlesSoon(t.gate.login()), 'the second login returns at once');
  await tick();
  assert.equal(t.of('loginWithBrowser').length, 1);
  browser.resolve({ refreshToken: TOKEN, email: EMAIL, verifiedAt: VERIFIED_AT });
  await first;
  assert.equal(t.of('loginWithBrowser').length, 1);
  assert.equal(t.of('startServer').length, 1);
  // Done: the next login runs again.
  await t.gate.login();
  assert.equal(t.of('loginWithBrowser').length, 2);
});

test('login and begin ignore each other while either runs', async () => {
  // A begin during a login: no check, no page, no server of its own.
  const a = setup();
  const browser = deferred();
  a.behavior.loginWithBrowser = () => browser.promise;
  const login = a.gate.login();
  assert.ok(await settlesSoon(a.gate.begin()), 'a begin during a login returns at once');
  await tick();
  assert.deepEqual(a.names(), ['loadConfig', 'loginWithBrowser']);
  browser.resolve({ refreshToken: TOKEN, email: EMAIL, verifiedAt: VERIFIED_AT });
  await login;
  assert.equal(a.of('startServer').length, 1);
  assert.equal(a.of('check').length, 0);

  // A login during a begin: no second browser.
  const b = setup();
  const check = deferred();
  b.behavior.check = () => check.promise;
  const begin = b.gate.begin();
  assert.ok(await settlesSoon(b.gate.login()), 'a login during a begin returns at once');
  await tick();
  assert.equal(b.of('loginWithBrowser').length, 0);
  check.resolve({ state: 'login', reason: 'none' });
  await begin;
  assert.equal(b.of('startServer').length, 0);
  assert.equal(b.of('show.login').length, 1);
});

test('login: settings that cannot be read stop the app before the browser opens', async () => {
  const t = setup();
  t.behavior.loadConfig = () => {
    throw new FakeAuthError('config', LEAKY);
  };
  await t.gate.login();
  assert.deepEqual(t.names(), ['loadConfig', 'show.stopped']);
  assert.deepEqual(t.of('show.stopped'), [['show.stopped', CONFIG_MESSAGE]]);
  assert.deepEqual(t.logs, ['gate: login failed']);
});

test('login: a sign-in that cannot be saved still starts the server, and the app counts as signed in', async () => {
  for (const error of [new Error(LEAKY), new TypeError(LEAKY)]) {
    const t = setup();
    t.behavior['store.save'] = () => {
      throw error;
    };
    await assert.doesNotReject(t.gate.login());
    assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'store.save', 'show.starting', 'startServer']);
    assert.deepEqual(t.logs, ['gate: save failed', 'gate: login ok']);
    // Signed in: a restart restarts the server, with no check.
    await t.gate.restart();
    assert.equal(t.of('restartServer').length, 1);
    assert.equal(t.of('check').length, 0);
  }
});

test('login: an answer that is not a sign-in is not saved and not started', async () => {
  const t = setup();
  t.behavior.loginWithBrowser = async () => undefined;
  await assert.doesNotReject(t.gate.login());
  assert.equal(t.of('store.save').length, 0);
  assert.equal(t.of('startServer').length, 0);
  assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]]);
  assert.deepEqual(t.logs, ['gate: login failed']);
});

test('login: an error that is not an AuthError stops the app with the fixed message and no code', async () => {
  const t = setup();
  t.behavior.loginWithBrowser = async () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.login());
  assert.equal(t.of('store.save').length, 0);
  assert.equal(t.of('startServer').length, 0);
  assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]]);
  assert.deepEqual(t.logs, ['gate: login failed']);
});

test('restart, required: before a sign-in it runs the check again; after one it restarts the server', async () => {
  // Stopped on bad settings: the sign-in never happened.
  const a = setup();
  a.behavior.loadConfig = () => {
    throw new Error(LEAKY);
  };
  await a.gate.begin();
  a.behavior.loadConfig = () => CONFIG;
  a.calls.length = 0;
  await a.gate.restart();
  assert.deepEqual(a.names(), ['show.starting', 'loadConfig', 'check', 'startServer']);
  assert.equal(a.of('restartServer').length, 0);

  // On the login page: not signed in either.
  const b = setup();
  b.behavior.check = async () => ({ state: 'login', reason: 'none' });
  await b.gate.begin();
  b.calls.length = 0;
  await b.gate.restart();
  assert.equal(b.of('check').length, 1);
  assert.equal(b.of('restartServer').length, 0);

  // Signed in: restart the server, no check, no page.
  const c = setup();
  await c.gate.begin();
  c.calls.length = 0;
  await c.gate.restart();
  assert.deepEqual(c.calls, [['restartServer']]);
});

test('restart, not required: always restarts the server', async () => {
  const t = setup({ required: false });
  await t.gate.restart();
  await t.gate.begin();
  await t.gate.restart();
  assert.deepEqual(t.names(), ['restartServer', 'startServer', 'restartServer']);
});

test('logout: stops the server, forgets the saved sign-in, shows the login page, in that order; the next restart checks again', async () => {
  const t = setup();
  await t.gate.begin();
  t.calls.length = 0;
  t.logs.length = 0;
  await t.gate.logout();
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: logout']);
  t.calls.length = 0;
  await t.gate.restart();
  assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'startServer']);
  assert.equal(t.of('restartServer').length, 0);
});

test('logout: a saved sign-in that cannot be removed does not stop the rest', async () => {
  const t = setup();
  await t.gate.begin();
  t.calls.length = 0;
  t.logs.length = 0;
  t.behavior['store.clear'] = () => {
    throw Object.assign(new Error(LEAKY), { code: 'EACCES' });
  };
  await assert.doesNotReject(t.gate.logout());
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: clear failed', 'gate: logout']);
  // Signed out all the same.
  await t.gate.restart();
  assert.equal(t.of('restartServer').length, 0);
  assert.equal(t.of('check').length, 1);
});

test('logout: a server that cannot be stopped does not keep the saved sign-in (cleared, login page shown, no stopped page)', async () => {
  const t = setup();
  await t.gate.begin();
  t.calls.length = 0;
  t.logs.length = 0;
  t.behavior.stopServer = () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.logout());
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.equal(t.of('store.clear').length, 1);
  assert.equal(t.of('show.stopped').length, 0);
  assert.deepEqual(t.logs, ['gate: stop failed', 'gate: logout']);
  for (const line of t.logs) {
    for (const secret of [TOKEN, EMAIL, 'boom', '/Users/joel', 'login.bin']) assert.ok(!line.includes(secret), `${line} has ${secret}`);
  }
  // Signed out all the same: a restart checks again.
  await t.gate.restart();
  assert.equal(t.of('check').length, 1);
  assert.equal(t.of('restartServer').length, 0);
});

test('logout: a rejecting stopServer, and a saved sign-in that cannot be removed either, still end on the login page', async () => {
  const t = setup();
  await t.gate.begin();
  t.calls.length = 0;
  t.logs.length = 0;
  t.behavior.stopServer = () => Promise.reject(new Error(LEAKY));
  t.behavior['store.clear'] = () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.logout());
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: stop failed', 'gate: clear failed', 'gate: logout']);
});

test('logout: ignored while a begin runs, which then finishes as normal; afterwards it works again', async () => {
  const t = setup();
  const check = deferred();
  t.behavior.check = () => check.promise;
  const begin = t.gate.begin();
  t.calls.length = 0;
  assert.ok(await settlesSoon(t.gate.logout()), 'logout returns at once');
  assert.deepEqual(t.calls, [], 'no stopServer, store.clear or show during the begin');
  assert.deepEqual(t.logs, ['gate: logout ignored']);
  check.resolve({ state: 'ok', email: EMAIL });
  await begin;
  assert.deepEqual(t.names(), ['startServer']);
  assert.deepEqual(t.logs, ['gate: logout ignored', 'gate: begin ok']);
  // Both finished: logout works as before.
  t.calls.length = 0;
  t.logs.length = 0;
  await t.gate.logout();
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: logout']);
});

test('logout: ignored while a login runs, which then saves and starts as normal; afterwards it works again', async () => {
  const t = setup();
  const browser = deferred();
  t.behavior.loginWithBrowser = () => browser.promise;
  const login = t.gate.login();
  t.calls.length = 0;
  assert.ok(await settlesSoon(t.gate.logout()), 'logout returns at once');
  assert.deepEqual(t.calls, [], 'no stopServer, store.clear or show during the login');
  assert.deepEqual(t.logs, ['gate: logout ignored']);
  browser.resolve({ refreshToken: TOKEN, email: EMAIL, verifiedAt: VERIFIED_AT });
  await login;
  assert.deepEqual(t.names(), ['store.save', 'show.starting', 'startServer']);
  assert.deepEqual(t.logs, ['gate: logout ignored', 'gate: login ok']);
  // Both finished: logout works as before.
  t.calls.length = 0;
  t.logs.length = 0;
  await t.gate.logout();
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: logout']);
});

test('logout during a restart is ignored: the restart finishes and the app stays signed in with its server running', async () => {
  const t = setup();
  await t.gate.begin();
  const restarted = deferred();
  t.behavior.restartServer = () => restarted.promise;
  t.calls.length = 0;
  t.logs.length = 0;
  const restart = t.gate.restart();
  assert.ok(await settlesSoon(t.gate.logout()), 'logout returns at once');
  assert.deepEqual(t.calls, [['restartServer']], 'no stopServer, store.clear or show.login during the restart');
  assert.deepEqual(t.logs, ['gate: logout ignored']);
  restarted.resolve();
  await restart;
  assert.deepEqual(t.names(), ['restartServer']);
  assert.equal(t.of('stopServer').length, 0);
  // Still signed in: the next restart restarts the server, with no check.
  t.behavior.restartServer = async () => {};
  await t.gate.restart();
  assert.deepEqual(t.names(), ['restartServer', 'restartServer']);
  assert.equal(t.of('check').length, 0);
});

test('restart, begin and login during a logout are ignored: the server is not restarted behind the logout', async () => {
  const t = setup();
  await t.gate.begin();
  const stopped = deferred();
  t.behavior.stopServer = () => stopped.promise;
  t.calls.length = 0;
  t.logs.length = 0;
  const logout = t.gate.logout();
  assert.ok(await settlesSoon(t.gate.restart()), 'restart returns at once');
  assert.ok(await settlesSoon(t.gate.begin()), 'begin returns at once');
  assert.ok(await settlesSoon(t.gate.login()), 'login returns at once');
  assert.deepEqual(t.calls, [['stopServer']], 'nothing but the stop while the server stops');
  assert.deepEqual(t.logs, ['gate: restart ignored', 'gate: begin ignored', 'gate: login ignored']);
  stopped.resolve();
  await logout;
  assert.deepEqual(t.calls, [['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: restart ignored', 'gate: begin ignored', 'gate: login ignored', 'gate: logout']);
  // Done: signed out, so the next restart goes through the check again.
  t.calls.length = 0;
  await t.gate.restart();
  assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'startServer']);
});

test('restart and login during a restart are ignored (a restart is not stacked on a restart)', async () => {
  const t = setup();
  await t.gate.begin();
  const restarted = deferred();
  t.behavior.restartServer = () => restarted.promise;
  t.calls.length = 0;
  t.logs.length = 0;
  const first = t.gate.restart();
  assert.ok(await settlesSoon(t.gate.restart()), 'the second restart returns at once');
  assert.ok(await settlesSoon(t.gate.login()), 'login returns at once');
  assert.ok(await settlesSoon(t.gate.begin()), 'begin returns at once');
  assert.deepEqual(t.calls, [['restartServer']]);
  assert.deepEqual(t.logs, ['gate: restart ignored', 'gate: login ignored', 'gate: begin ignored']);
  restarted.resolve();
  await first;
  assert.deepEqual(t.calls, [['restartServer']]);
});

test('a restart that is routed to begin takes the running flag once: one begin, and the flag is free afterwards', async () => {
  const t = setup();
  const check = deferred();
  t.behavior.check = () => check.promise;
  const restart = t.gate.restart();
  assert.ok(await settlesSoon(t.gate.restart()), 'a second restart returns at once');
  assert.equal(t.of('check').length, 1);
  assert.deepEqual(t.logs, ['gate: begin ignored']);
  check.resolve({ state: 'ok', email: EMAIL });
  await restart;
  assert.equal(t.of('startServer').length, 1);
  // Free again, and signed in: a restart restarts the server.
  await t.gate.restart();
  assert.equal(t.of('restartServer').length, 1);
  assert.equal(t.of('check').length, 1);
});

test('the running flag is released after a restart that throws, and after a logout', async () => {
  const t = setup();
  await t.gate.begin();
  t.behavior.restartServer = () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.restart());
  assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]]);
  // Free: a restart that works, then a logout, both run.
  t.behavior.restartServer = async () => {};
  t.calls.length = 0;
  t.logs.length = 0;
  await t.gate.restart();
  assert.deepEqual(t.calls, [['restartServer']]);
  await t.gate.logout();
  assert.deepEqual(t.calls, [['restartServer'], ['stopServer'], ['store.clear'], ['show.login', {}]]);
  assert.deepEqual(t.logs, ['gate: logout']);
  // Free after the logout (and after a logout whose last step threw): login and begin run.
  t.behavior['show.login'] = () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.logout());
  t.behavior['show.login'] = () => {};
  t.calls.length = 0;
  await t.gate.login();
  assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'store.save', 'show.starting', 'startServer']);
});

test('login: an answer that is not a complete sign-in is not saved, not started and not remembered', async () => {
  const answers = [
    undefined,
    null,
    {},
    { refreshToken: '', email: 'a@b.c', verifiedAt: 1 },
    { refreshToken: 't', email: '', verifiedAt: 1 },
    { refreshToken: 't', email: 'a@b.c' },
    { refreshToken: 't', email: 'a@b.c', verifiedAt: '1' },
    { refreshToken: 't', email: 'a@b.c', verifiedAt: NaN },
    { refreshToken: 't', email: 'a@b.c', verifiedAt: Infinity },
    { refreshToken: 5, email: 'a@b.c', verifiedAt: 1 },
    { refreshToken: 't', email: ['a@b.c'], verifiedAt: 1 },
    'refresh-token',
  ];
  for (const answer of answers) {
    const label = JSON.stringify(answer);
    const t = setup();
    t.behavior.loginWithBrowser = async () => answer;
    await assert.doesNotReject(t.gate.login(), label);
    assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'show.stopped'], label);
    assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]], label);
    assert.deepEqual(t.logs, ['gate: login failed'], label);
    // Not remembered as signed in: a restart goes through the check.
    t.calls.length = 0;
    await t.gate.restart();
    assert.deepEqual(t.names(), ['show.starting', 'loadConfig', 'check', 'startServer'], label);
  }
});

test('login: a complete sign-in is saved and started; its token and email stay out of the log', async () => {
  const t = setup();
  t.behavior.loginWithBrowser = async () => ({ refreshToken: TOKEN, email: EMAIL, verifiedAt: 0 });
  await t.gate.login();
  assert.deepEqual(t.names(), ['loadConfig', 'loginWithBrowser', 'store.save', 'show.starting', 'startServer']);
  assert.deepEqual(t.of('store.save'), [['store.save', { refreshToken: TOKEN, email: EMAIL, lastVerifiedAt: 0 }]]);
  assert.deepEqual(t.logs, ['gate: login ok']);
});

test('no method ever rejects: an unexpected error stops the app with the fixed message and a result code', async () => {
  const boom = () => {
    throw new Error(LEAKY);
  };
  const cases = [
    {
      name: 'begin: check throws',
      method: 'begin',
      prepare: (t) => { t.behavior.check = boom; },
      log: 'gate: begin failed',
    },
    {
      name: 'begin: starting the server throws',
      method: 'begin',
      prepare: (t) => { t.behavior.startServer = boom; },
      log: 'gate: begin failed',
    },
    {
      name: 'begin: show.starting throws',
      method: 'begin',
      prepare: (t) => { t.behavior['show.starting'] = boom; },
      log: 'gate: begin failed',
    },
    {
      name: 'begin, not required: starting the server throws',
      method: 'begin',
      required: false,
      prepare: (t) => { t.behavior.startServer = boom; },
      log: 'gate: begin failed',
    },
    {
      name: 'login: starting the server throws',
      method: 'login',
      prepare: (t) => { t.behavior.startServer = boom; },
      log: 'gate: login failed',
    },
    {
      name: 'login: show.starting throws',
      method: 'login',
      prepare: (t) => { t.behavior['show.starting'] = boom; },
      log: 'gate: login failed',
    },
    {
      name: 'logout: show.login throws',
      method: 'logout',
      prepare: (t) => { t.behavior['show.login'] = boom; },
      log: 'gate: logout failed',
    },
    {
      name: 'restart: restarting the server throws',
      method: 'restart',
      signedIn: true,
      prepare: (t) => { t.behavior.restartServer = boom; },
      log: 'gate: restart failed',
    },
    {
      name: 'restart, not required: restarting the server throws',
      method: 'restart',
      required: false,
      prepare: (t) => { t.behavior.restartServer = boom; },
      log: 'gate: restart failed',
    },
  ];
  for (const c of cases) {
    const t = setup({ required: c.required });
    if (c.signedIn) await t.gate.begin();
    t.logs.length = 0;
    t.calls.length = 0;
    c.prepare(t);
    await assert.doesNotReject(t.gate[c.method](), c.name);
    assert.deepEqual(t.of('show.stopped'), [['show.stopped', UNKNOWN_MESSAGE]], c.name);
    assert.deepEqual(t.logs, [c.log], c.name);
  }
});

test('no method rejects when the window or the log themselves throw', async () => {
  const t = setup();
  t.behavior.check = async () => {
    throw new Error(LEAKY);
  };
  t.behavior['show.stopped'] = () => {
    throw new Error(LEAKY);
  };
  t.behavior.log = () => {
    throw new Error(LEAKY);
  };
  await assert.doesNotReject(t.gate.begin());
  assert.equal(t.of('show.stopped').length, 1);
  // Not stuck on the running flag.
  t.behavior.check = async () => ({ state: 'ok', email: EMAIL });
  await assert.doesNotReject(t.gate.begin());
  assert.equal(t.of('startServer').length, 1);
});

test('the log has result codes only: no token, email, error message or path', async () => {
  const secrets = [TOKEN, EMAIL, 'boom', '/Users/joel', 'login.bin'];
  const logs = [];
  const stopped = [];
  const run = async (prepare, method, { signIn = false } = {}) => {
    const t = setup();
    if (signIn) await t.gate.begin();
    prepare(t.behavior);
    await t.gate[method]();
    logs.push(...t.logs);
    stopped.push(...t.of('show.stopped').map(([, message]) => message));
  };
  const leak = () => {
    throw new Error(LEAKY);
  };
  await run((b) => { b.check = leak; }, 'begin');
  await run((b) => { b.loadConfig = leak; }, 'begin');
  await run((b) => { b.check = async () => ({ state: 'login', reason: 'none' }); }, 'begin');
  await run((b) => { b.check = async () => ({ state: 'ok', email: EMAIL }); }, 'begin');
  await run((b) => { b.loginWithBrowser = async () => { throw new FakeAuthError('denied', LEAKY); }; }, 'login');
  await run((b) => { b.loginWithBrowser = leak; }, 'login');
  await run((b) => { b['store.save'] = leak; }, 'login');
  await run((b) => { b['store.clear'] = leak; }, 'logout', { signIn: true });
  await run((b) => { b.stopServer = leak; }, 'logout', { signIn: true });
  await run((b) => { b.restartServer = leak; }, 'restart', { signIn: true });

  assert.ok(logs.length >= 8, `lines logged: ${logs.length}`);
  for (const line of logs) {
    assert.match(line, /^gate: [a-z ]+$/, line);
    for (const secret of secrets) assert.ok(!line.includes(secret), `${line} has ${secret}`);
  }
  for (const message of stopped) assert.ok([CONFIG_MESSAGE, UNKNOWN_MESSAGE].includes(message), message);
  for (const line of [
    'gate: begin failed', 'gate: login failed denied', 'gate: save failed', 'gate: clear failed', 'gate: stop failed',
  ]) {
    assert.ok(logs.includes(line), `${line} is logged`);
  }
});
