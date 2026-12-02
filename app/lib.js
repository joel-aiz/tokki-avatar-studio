'use strict';
// The shell's plain functions. No Electron in here: `node --test` loads this file (test/lib.test.js).
const fs = require('fs');
const net = require('net');
const path = require('path');
const { pathToFileURL } = require('url');
const { execFileSync } = require('child_process');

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

/** The folder the app keeps the designers' work in (and, under it, Electron's own state): `home`'s Application Support. */
function dataDir(home) {
  return path.join(home, 'Library', 'Application Support', 'Avatar Studio');
}

// Taken out of the environment the server inherits: they would send its Python or its Node-based tools (`claude`) somewhere
// else than the app's own Python.
const DROPPED_ENV = ['ELECTRON_RUN_AS_NODE', 'NODE_OPTIONS', 'PYTHONHOME', 'PYTHONPATH'];

/**
 * The environment the studio server runs in: `base` (not changed) without DROPPED_ENV, plus what the app sets. The
 * folders it writes are under `home`: the data (catalogs, work, settings), the exports (Lottie, GIF, 작업 내보내기).
 * Its own values win over the same names in `base`; the other AVATAR_* variables of `base` pass through (the server
 * reads those first), as do PATH, HOME and SHELL.
 */
function serverEnv(home, base, version) {
  const env = { ...base };
  for (const name of DROPPED_ENV) delete env[name];
  return {
    ...env,
    AVATAR_APP: '1',
    AVATAR_DATA_DIR: dataDir(home),
    AVATAR_OUTPUT_DIR: path.join(home, 'Documents', 'Avatar Studio', 'Exports'),
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONNOUSERSITE: '1',   // (no packages from the user's own site-packages in the app's Python)
    PYTHONUNBUFFERED: '1',   // (the log shows a line when it is printed)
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

/**
 * Whether `url` is the `file:` address of the app's own page `name` in `pagesDir` (a `?query` after it is allowed, a `#fragment`
 * is not): the frames whose messages the shell obeys (the login page's sign-in). Compared as addresses, so `..` and escapes
 * in the path do not pass, and neither does another host. `url` that is not an address at all (undefined, '') is false.
 */
function isAppPage(url, pagesDir, name) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch (e) {
    return false;  // (not an address at all)
  }
  return parsed.protocol === 'file:'
    && parsed.host === ''
    && parsed.hash === ''
    && parsed.pathname === pathToFileURL(path.join(pagesDir, name)).pathname;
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

/** The pid a pid file names: an integer above 1, else null (no file, not a number). */
function readPidFile(file) {
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (e) {
    return null;
  }
  if (!/^\s*\d+\s*$/.test(text)) return null;
  const pid = Number(text);
  return Number.isSafeInteger(pid) && pid > 1 ? pid : null;
}

function writePidFile(file, pid) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${pid}\n`);
}

/** Removes the pid file when it names `pid` (a newer server's file is left alone). */
function removePidFile(file, pid) {
  if (readPidFile(file) === pid) fs.rmSync(file, { force: true });
}

/** Whether `pid` is a live process whose command line has `studio_server.py` (a dead pid, or one another program got, is not). */
function isStudioServerPid(pid) {
  if (!Number.isSafeInteger(pid) || pid <= 1) return false;
  try {
    return execFileSync('ps', ['-o', 'command=', '-p', String(pid)], { encoding: 'utf8' }).includes('studio_server.py');
  } catch (e) {
    return false;  // (ps exits 1 when there is no such process)
  }
}

/**
 * A studio server an earlier run of the app left (the app crashed or was force-quit, its pid file stayed): its group is
 * ended and the file removed, before a new server starts on a port of its own and writes the same folders. A file that
 * names no process, or one that is not a studio server (the pid was given to another program), is only removed.
 * Resolves to the pid ended, else null.
 */
async function reapOrphan(pidFile, graceMs) {
  const pid = readPidFile(pidFile);
  if (pid !== null && isStudioServerPid(pid)) {
    await killTree(pid, graceMs);
    fs.rmSync(pidFile, { force: true });
    return pid;
  }
  fs.rmSync(pidFile, { force: true });
  return null;
}

/**
 * reapOrphan that never stops a start: what goes wrong (a pid file that cannot be removed, a group the app may not
 * signal) is told to `log` as a line for server.log, and the new server starts anyway. Resolves to the pid ended, else null.
 */
async function reapOrphanOrLog(pidFile, log, graceMs) {
  try {
    return await reapOrphan(pidFile, graceMs);
  } catch (e) {
    log(`[shell ${new Date().toISOString()}] could not end what an earlier run left (${(e && (e.code || e.message)) || e}); starting anyway\n`);
    return null;
  }
}

module.exports = {
  freePort, dataDir, serverEnv, pythonCommand, isStudioUrl, isAppPage, isOpenableUrl, killTree,
  readPidFile, writePidFile, removePidFile, isStudioServerPid, reapOrphan, reapOrphanOrLog,
};
