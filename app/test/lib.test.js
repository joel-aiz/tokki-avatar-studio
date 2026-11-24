'use strict';
// node --test test/ : the pure functions of lib.js (no Electron here).
const test = require('node:test');
const assert = require('node:assert/strict');
const net = require('node:net');
const path = require('node:path');
const { spawn, execFileSync } = require('node:child_process');

const lib = require('../lib');

function listen(port) {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => resolve(server));
  });
}

function close(server) {
  return new Promise((resolve) => server.close(resolve));
}

test('freePort: a port nothing listens on, one the caller can then bind', async () => {
  const port = await lib.freePort();
  assert.ok(Number.isInteger(port) && port > 1023 && port < 65536, `port ${port}`);
  const server = await listen(port);
  await close(server);
});

test('freePort: never a port that is in use', async () => {
  const busy = await listen(0);
  const busyPort = busy.address().port;
  try {
    for (let i = 0; i < 25; i++) {
      assert.notEqual(await lib.freePort(), busyPort);
    }
  } finally {
    await close(busy);
  }
});

test('serverEnv: the four variables and the version, the base kept as it was', () => {
  const base = { PATH: '/usr/bin', LANG: 'ko_KR.UTF-8' };
  const env = lib.serverEnv('/Users/joel', base, '20261124-abc1234');
  assert.equal(env.AVATAR_APP, '1');
  assert.equal(env.AVATAR_DATA_DIR, '/Users/joel/Library/Application Support/Avatar Studio');
  assert.equal(env.AVATAR_OUTPUT_DIR, '/Users/joel/Documents/Avatar Studio/Exports');
  assert.equal(env.PYTHONDONTWRITEBYTECODE, '1');
  assert.equal(env.APP_VERSION, '20261124-abc1234');
  assert.equal(env.PATH, '/usr/bin');
  assert.equal(env.LANG, 'ko_KR.UTF-8');
  assert.deepEqual(base, { PATH: '/usr/bin', LANG: 'ko_KR.UTF-8' }, 'the base object is not changed');
});

test('serverEnv: a home with spaces and Korean letters is used as it is', () => {
  const home = '/Users/김 조엘/내 폴더';
  const env = lib.serverEnv(home, {}, 'dev');
  assert.equal(env.AVATAR_DATA_DIR, path.join(home, 'Library', 'Application Support', 'Avatar Studio'));
  assert.equal(env.AVATAR_OUTPUT_DIR, path.join(home, 'Documents', 'Avatar Studio', 'Exports'));
});

test('serverEnv: its own values win over the same names in the base', () => {
  const env = lib.serverEnv('/h', {
    AVATAR_APP: '0', AVATAR_DATA_DIR: '/elsewhere', AVATAR_OUTPUT_DIR: '/elsewhere/out',
    PYTHONDONTWRITEBYTECODE: '', APP_VERSION: 'old',
  }, 'new');
  assert.equal(env.AVATAR_APP, '1');
  assert.equal(env.AVATAR_DATA_DIR, '/h/Library/Application Support/Avatar Studio');
  assert.equal(env.AVATAR_OUTPUT_DIR, '/h/Documents/Avatar Studio/Exports');
  assert.equal(env.PYTHONDONTWRITEBYTECODE, '1');
  assert.equal(env.APP_VERSION, 'new');
});

test('serverEnv: other AVATAR_* variables of the base pass through (they win in the server)', () => {
  const env = lib.serverEnv('/h', { AVATAR_CATALOGS_DIR: '/mine/catalogs' }, 'v');
  assert.equal(env.AVATAR_CATALOGS_DIR, '/mine/catalogs');
});

test('pythonCommand: the app runs its own Python and the copy of the sources', () => {
  const resources = '/Applications/Avatar Studio.app/Contents/Resources';
  assert.deepEqual(lib.pythonCommand(resources, false, '/repo'), {
    python: '/Applications/Avatar Studio.app/Contents/Resources/python/bin/python3',
    script: '/Applications/Avatar Studio.app/Contents/Resources/studio/tools/studio_server.py',
    cwd: '/Applications/Avatar Studio.app/Contents/Resources/studio',
  });
});

test('pythonCommand: the dev run uses the repository .venv and its sources', () => {
  assert.deepEqual(lib.pythonCommand('/ignored', true, '/Users/joel/Worksapce/avatar-studio'), {
    python: '/Users/joel/Worksapce/avatar-studio/.venv/bin/python',
    script: '/Users/joel/Worksapce/avatar-studio/tools/studio_server.py',
    cwd: '/Users/joel/Worksapce/avatar-studio',
  });
});

test('isStudioUrl: this server only', () => {
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765/viewer.html', 8765), true);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765/', 8765), true);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765/api/catalogs?x=1#y', 8765), true);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765', 8765), true);
});

test('isStudioUrl: another port, another host or scheme is not the studio', () => {
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8766/viewer.html', 8765), false);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:876/', 8765), false);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:87650/', 8765), false);
  assert.equal(lib.isStudioUrl('http://localhost:8765/', 8765), false);
  assert.equal(lib.isStudioUrl('http://example.com/', 8765), false);
  assert.equal(lib.isStudioUrl('https://127.0.0.1:8765/', 8765), false);
  assert.equal(lib.isStudioUrl('file:///Users/joel/app/pages/starting.html', 8765), false);
  assert.equal(lib.isStudioUrl('about:blank', 8765), false);
  assert.equal(lib.isStudioUrl('javascript:alert(1)', 8765), false);
});

test('isStudioUrl: addresses made to look like the studio are not', () => {
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765@example.com/', 8765), false);
  assert.equal(lib.isStudioUrl('http://127.0.0.1:8765.example.com/', 8765), false);
  assert.equal(lib.isStudioUrl('http://127.0.0.1.example.com:8765/', 8765), false);
  assert.equal(lib.isStudioUrl('', 8765), false);
  assert.equal(lib.isStudioUrl('not a url', 8765), false);
  assert.equal(lib.isStudioUrl(undefined, 8765), false);
});

test('isOpenableUrl: web and mail addresses only', () => {
  assert.equal(lib.isOpenableUrl('https://example.com/a?b=1'), true);
  assert.equal(lib.isOpenableUrl('http://example.com/'), true);
  assert.equal(lib.isOpenableUrl('mailto:someone@example.com'), true);
  assert.equal(lib.isOpenableUrl('file:///Applications/Calculator.app'), false);
  assert.equal(lib.isOpenableUrl('javascript:alert(1)'), false);
  assert.equal(lib.isOpenableUrl('data:text/html,<b>x</b>'), false);
  assert.equal(lib.isOpenableUrl('blob:http://127.0.0.1:8765/abc'), false);
  assert.equal(lib.isOpenableUrl('vscode://file/etc/passwd'), false);
  assert.equal(lib.isOpenableUrl('not a url'), false);
  assert.equal(lib.isOpenableUrl(undefined), false);
});

// The pids in a process group (pgrep -g), empty when none is left.
function groupPids(pgid) {
  try {
    return execFileSync('pgrep', ['-g', String(pgid)], { encoding: 'utf8' }).split('\n').filter(Boolean).map(Number);
  } catch (e) {
    if (e.status === 1) return [];  // pgrep: nothing matched
    throw e;
  }
}

async function until(check, ms = 5000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    const got = check();
    if (got) return got;
    await new Promise((r) => setTimeout(r, 25));
  }
  return check();
}

async function startGroup(script) {
  const child = spawn('sh', ['-c', script], { detached: true, stdio: 'ignore' });
  child.unref();
  const pids = await until(() => {
    const now = groupPids(child.pid);
    return now.length >= 2 ? now : null;  // (the shell and the two sleeps, or one of them in the shell's place)
  });
  assert.ok(pids && pids.length >= 2, `a group of at least 2 processes started (got ${pids})`);
  return child;
}

test('killTree: ends every process of the group the server started', async () => {
  const child = await startGroup('sleep 60 & sleep 60');
  try {
    await lib.killTree(child.pid);
    assert.deepEqual(groupPids(child.pid), []);
  } finally {
    try { process.kill(-child.pid, 'SIGKILL'); } catch (e) { /* already gone */ }
  }
});

test('killTree: a group that ignores SIGTERM is killed after the grace time', async () => {
  const child = await startGroup('trap "" TERM; sleep 60 & sleep 60');
  try {
    const started = Date.now();
    await lib.killTree(child.pid, 300);
    assert.ok(Date.now() - started >= 250, 'it waited for the group to leave by itself first');
    assert.deepEqual(groupPids(child.pid), []);
  } finally {
    try { process.kill(-child.pid, 'SIGKILL'); } catch (e) { /* already gone */ }
  }
});

test('killTree: a group that is already gone is not an error', async () => {
  const child = spawn('true', [], { detached: true, stdio: 'ignore' });
  await new Promise((r) => child.once('exit', r));
  await lib.killTree(child.pid);
});

test('killTree: refuses a pid that would signal this app\'s own group or every process', async () => {
  for (const pid of [0, 1, -1, NaN, undefined, '123']) {
    await assert.rejects(lib.killTree(pid), /not a process id/);
  }
});
