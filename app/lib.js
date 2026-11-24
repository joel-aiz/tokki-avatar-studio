'use strict';
// The shell's plain functions. No Electron in here: `node --test` loads this file (test/lib.test.js).
const net = require('net');
const path = require('path');

/** A port on 127.0.0.1 nothing listens on (the studio server binds that address only). */
function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

/**
 * The environment the studio server runs in: `base` (not changed) plus what the app sets. The folders it writes are
 * under `home`: the data (catalogs, work, settings), the exports (Lottie, GIF, 작업 내보내기). Its own values win over
 * the same names in `base`; the other AVATAR_* variables of `base` pass through (the server reads those first).
 */
function serverEnv(home, base, version) {
  return {
    ...base,
    AVATAR_APP: '1',
    AVATAR_DATA_DIR: path.join(home, 'Library', 'Application Support', 'Avatar Studio'),
    AVATAR_OUTPUT_DIR: path.join(home, 'Documents', 'Avatar Studio', 'Exports'),
    PYTHONDONTWRITEBYTECODE: '1',
    APP_VERSION: version,
  };
}

/** What runs the server: in the app its own Python and the copy of the sources, in dev the repository's. */
function pythonCommand(resources, dev, repo) {
  if (dev) {
    return {
      python: path.join(repo, '.venv', 'bin', 'python'),
      script: path.join(repo, 'tools', 'studio_server.py'),
      cwd: repo,
    };
  }
  const studio = path.join(resources, 'studio');
  return {
    python: path.join(resources, 'python', 'bin', 'python3'),
    script: path.join(studio, 'tools', 'studio_server.py'),
    cwd: studio,
  };
}

/** Whether `url` is a page of this studio server (http://127.0.0.1:<port>/...). Anything else goes to the browser. */
function isStudioUrl(url, port) {
  let parsed;
  let expected;
  try {
    parsed = new URL(url);
    expected = new URL(`http://127.0.0.1:${port}/`);
  } catch (e) {
    return false;  // (not an address at all)
  }
  return parsed.protocol === 'http:'
    && parsed.hostname === '127.0.0.1'
    && parsed.port === expected.port
    && !parsed.username
    && !parsed.password;
}

/** Whether `url` may be handed to the system (`shell.openExternal`): a web page or a mail address, nothing that starts an app. */
function isOpenableUrl(url) {
  try {
    return ['http:', 'https:', 'mailto:'].includes(new URL(url).protocol);
  } catch (e) {
    return false;
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Whether the process group still has a process (EPERM: there is one that is not ours).
function groupAlive(pgid) {
  try {
    process.kill(-pgid, 0);
    return true;
  } catch (e) {
    return e.code === 'EPERM';
  }
}

// A signal to the whole group; false when the group is gone.
function signalGroup(pgid, signal) {
  try {
    process.kill(-pgid, signal);
    return true;
  } catch (e) {
    if (e.code === 'ESRCH') return false;
    throw e;
  }
}

/**
 * Ends the process group `pid` leads (the server started with `detached: true` leads its own, and its jobs and
 * `claude -p` stay in it): SIGTERM, then SIGKILL for what is left after `graceMs` (3 s). Resolves when the group is gone.
 */
async function killTree(pid, graceMs = 3000) {
  // (0 would be this app's own group, 1 and below every process: never a group but a started server's)
  if (!Number.isInteger(pid) || pid <= 1) throw new Error(`killTree: not a process id: ${pid}`);
  if (!signalGroup(pid, 'SIGTERM')) return;
  const deadline = Date.now() + graceMs;
  while (groupAlive(pid) && Date.now() < deadline) await sleep(50);
  if (!groupAlive(pid)) return;
  signalGroup(pid, 'SIGKILL');
  const gone = Date.now() + 2000;
  while (groupAlive(pid) && Date.now() < gone) await sleep(25);
}

module.exports = { freePort, serverEnv, pythonCommand, isStudioUrl, isOpenableUrl, killTree };
