'use strict';
// npm test (node --test test/*.test.js): the plain functions of lib.js (no Electron here).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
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

test('serverEnv: the four variables, the Python settings and the version, the base kept as it was', () => {
  const base = { PATH: '/usr/bin', LANG: 'ko_KR.UTF-8' };
  const env = lib.serverEnv('/Users/joel', base, '20261124-abc1234');
  assert.equal(env.AVATAR_APP, '1');
  assert.equal(env.AVATAR_DATA_DIR, '/Users/joel/Library/Application Support/Avatar Studio');
  assert.equal(env.AVATAR_OUTPUT_DIR, '/Users/joel/Documents/Avatar Studio/Exports');
  assert.equal(env.PYTHONDONTWRITEBYTECODE, '1');
  assert.equal(env.PYTHONNOUSERSITE, '1');
  assert.equal(env.PYTHONUNBUFFERED, '1');
  assert.equal(env.APP_VERSION, '20261124-abc1234');
  assert.equal(env.PATH, '/usr/bin');
  assert.equal(env.LANG, 'ko_KR.UTF-8');
  assert.deepEqual(base, { PATH: '/usr/bin', LANG: 'ko_KR.UTF-8' }, 'the base object is not changed');
});

test('serverEnv: what would send the app\'s Python or Node tools elsewhere is not passed on', () => {
  const base = {
    PATH: '/usr/bin', HOME: '/Users/joel', SHELL: '/bin/zsh',
    ELECTRON_RUN_AS_NODE: '1', NODE_OPTIONS: '--inspect', PYTHONHOME: '/elsewhere', PYTHONPATH: '/elsewhere/lib',
  };
  const env = lib.serverEnv('/Users/joel', base, 'v');
  for (const name of ['ELECTRON_RUN_AS_NODE', 'NODE_OPTIONS', 'PYTHONHOME', 'PYTHONPATH']) {
    assert.equal(name in env, false, `${name} is dropped`);
    assert.ok(name in base, `${name} stays in the base object`);
  }
  assert.equal(env.PATH, '/usr/bin');
  assert.equal(env.HOME, '/Users/joel');
  assert.equal(env.SHELL, '/bin/zsh');
});

test('dataDir: the app\'s data folder under the home', () => {
  assert.equal(lib.dataDir('/Users/joel'), '/Users/joel/Library/Application Support/Avatar Studio');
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
    PYTHONDONTWRITEBYTECODE: '', PYTHONNOUSERSITE: '0', PYTHONUNBUFFERED: '', APP_VERSION: 'old',
  }, 'new');
  assert.equal(env.AVATAR_APP, '1');
  assert.equal(env.AVATAR_DATA_DIR, '/h/Library/Application Support/Avatar Studio');
  assert.equal(env.AVATAR_OUTPUT_DIR, '/h/Documents/Avatar Studio/Exports');
  assert.equal(env.PYTHONDONTWRITEBYTECODE, '1');
  assert.equal(env.PYTHONNOUSERSITE, '1');
  assert.equal(env.PYTHONUNBUFFERED, '1');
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

test('isAppPage: the file address of that page, with or without a query', () => {
  const login = pathToFileURL('/x/pages/login.html').href;
  assert.equal(lib.isAppPage(login, '/x/pages', 'login.html'), true);
  assert.equal(lib.isAppPage(`${login}?reason=none`, '/x/pages', 'login.html'), true);
  assert.equal(lib.isAppPage(`${login}?offline=1&error=network`, '/x/pages', 'login.html'), true);
  const spaced = pathToFileURL('/Users/조엘/My App/pages/login.html').href;
  assert.equal(lib.isAppPage(spaced, '/Users/조엘/My App/pages', 'login.html'), true, 'a folder with spaces and Korean letters');
});

test('isAppPage: another page, another folder, another scheme or host is not that page', () => {
  assert.equal(lib.isAppPage(pathToFileURL('/x/pages/stopped.html').href, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage(pathToFileURL('/x/pages/login.html.evil').href, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage(pathToFileURL('/x/pages/sub/login.html').href, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage(`${pathToFileURL('/x/pages/login.html').href}#x`, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('file:///tmp/login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('file:///x/pages/../login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('file:///x/pages/%6Cogin.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('file://evil.example/x/pages/login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('http://127.0.0.1:1/login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('http://127.0.0.1:1/x/pages/login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('https://example.com/x/pages/login.html', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('about:blank', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('javascript:alert(1)', '/x/pages', 'login.html'), false);
});

test('isAppPage: nothing, or something that is not an address, is not a page', () => {
  assert.equal(lib.isAppPage(undefined, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage(null, '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage('not a url', '/x/pages', 'login.html'), false);
  assert.equal(lib.isAppPage({}, '/x/pages', 'login.html'), false);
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

// ---- the pid file of the server and the orphan an earlier run left ----

function tempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'avatar-shell-test-'));
}

// A real process whose command line has studio_server.py (a shell with it as $0), leading its own group as the app's
// server does, with a child of its own to see the whole group go.
async function startDummyServer() {
  const child = spawn('sh', ['-c', 'sleep 60 & wait', 'studio_server.py'], { detached: true, stdio: 'ignore' });
  child.unref();
  const pids = await until(() => {
    const now = groupPids(child.pid);
    return now.length >= 2 ? now : null;
  });
  assert.ok(pids && pids.length >= 2, `the dummy server started (got ${pids})`);
  return child;
}

function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function killGroupQuietly(pid) {
  try { process.kill(-pid, 'SIGKILL'); } catch (e) { /* already gone */ }
}

test('readPidFile: the pid in the file, nothing for a missing file or a bad value', () => {
  const dir = tempDir();
  try {
    const file = path.join(dir, 'server.pid');
    assert.equal(lib.readPidFile(file), null, 'no file');
    fs.writeFileSync(file, ' 4242\n');
    assert.equal(lib.readPidFile(file), 4242);
    for (const bad of ['', 'abc', '12 34', '-5', '0', '1', '1.5', '99999999999999999999']) {
      fs.writeFileSync(file, bad);
      assert.equal(lib.readPidFile(file), null, `"${bad}"`);
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('writePidFile and removePidFile: written where asked, removed only when it names that pid', () => {
  const dir = tempDir();
  try {
    const file = path.join(dir, 'logs', 'server.pid');
    lib.writePidFile(file, 4242);
    assert.equal(lib.readPidFile(file), 4242);
    lib.removePidFile(file, 4243);
    assert.equal(lib.readPidFile(file), 4242, 'another pid\'s file stays');
    lib.removePidFile(file, 4242);
    assert.equal(fs.existsSync(file), false);
    lib.removePidFile(file, 4242);  // (already gone: no error)
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('isStudioServerPid: a live process with studio_server.py in its command line, nothing else', async () => {
  const dummy = await startDummyServer();
  const other = spawn('sleep', ['60'], { detached: true, stdio: 'ignore' });
  other.unref();
  const gone = spawn('true', [], { stdio: 'ignore' });
  await new Promise((r) => gone.once('exit', r));
  try {
    assert.equal(lib.isStudioServerPid(dummy.pid), true);
    assert.equal(lib.isStudioServerPid(other.pid), false, 'another program');
    assert.equal(lib.isStudioServerPid(process.pid), false, 'this test process');
    assert.equal(lib.isStudioServerPid(gone.pid), false, 'a pid that is dead');
    for (const bad of [0, 1, -1, NaN, undefined, '123']) assert.equal(lib.isStudioServerPid(bad), false);
  } finally {
    killGroupQuietly(dummy.pid);
    killGroupQuietly(other.pid);
  }
});

test('reapOrphan: a server an earlier run left is ended with its group and the file removed', async () => {
  const dir = tempDir();
  const dummy = await startDummyServer();
  try {
    const file = path.join(dir, 'server.pid');
    lib.writePidFile(file, dummy.pid);
    assert.equal(await lib.reapOrphan(file), dummy.pid);
    assert.deepEqual(groupPids(dummy.pid), [], 'the whole group is gone');
    assert.equal(fs.existsSync(file), false);
  } finally {
    killGroupQuietly(dummy.pid);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('reapOrphan: a pid file naming a dead process is only removed', async () => {
  const dir = tempDir();
  const gone = spawn('true', [], { stdio: 'ignore' });
  await new Promise((r) => gone.once('exit', r));
  try {
    const file = path.join(dir, 'server.pid');
    lib.writePidFile(file, gone.pid);
    assert.equal(await lib.reapOrphan(file), null);
    assert.equal(fs.existsSync(file), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('reapOrphan: a pid another program got is left running, the file removed', async () => {
  const dir = tempDir();
  const other = spawn('sleep', ['60'], { detached: true, stdio: 'ignore' });
  other.unref();
  try {
    const file = path.join(dir, 'server.pid');
    lib.writePidFile(file, other.pid);
    assert.equal(await lib.reapOrphan(file), null);
    assert.equal(alive(other.pid), true, 'the other program was not touched');
    assert.equal(fs.existsSync(file), false);
  } finally {
    killGroupQuietly(other.pid);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('reapOrphan: no file, or one that is not a pid, ends nothing and is not an error', async () => {
  const dir = tempDir();
  try {
    const file = path.join(dir, 'server.pid');
    assert.equal(await lib.reapOrphan(file), null);
    fs.writeFileSync(file, 'not a pid');
    assert.equal(await lib.reapOrphan(file), null);
    assert.equal(fs.existsSync(file), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('reapOrphanOrLog: a pid file that cannot be removed is told to the log and does not stop the start', async () => {
  const dir = tempDir();
  const gone = spawn('true', [], { stdio: 'ignore' });
  await new Promise((r) => gone.once('exit', r));
  const file = path.join(dir, 'server.pid');
  lib.writePidFile(file, gone.pid);
  fs.chmodSync(dir, 0o500);  // (the folder may not be written: the file stays)
  try {
    await assert.rejects(lib.reapOrphan(file), { code: 'EACCES' });  // (what would stop every start)
    const said = [];
    assert.equal(await lib.reapOrphanOrLog(file, (line) => said.push(line)), null);
    assert.equal(said.length, 1);
    assert.match(said[0], /^\[shell .+\] could not end what an earlier run left \(EACCES\); starting anyway\n$/);
    const ended = [];  // (nothing wrong: nothing said)
    fs.chmodSync(dir, 0o700);
    assert.equal(await lib.reapOrphanOrLog(file, (line) => ended.push(line)), null);
    assert.deepEqual(ended, []);
    assert.equal(fs.existsSync(file), false);
  } finally {
    fs.chmodSync(dir, 0o700);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
