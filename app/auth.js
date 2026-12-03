'use strict';
// The Google sign-in's plain functions: the settings file, whether the app asks for a sign-in (and the build flags that
// can turn it off in a build made with --no-login), the ID token check, the
// requests to Google (the login in the browser, the check of a saved sign-in), the saved sign-in (an encrypted file) and the
// check of it when the app starts.
// No Electron in here: `node --test` loads this file (test/auth.test.js).
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const path = require('path');

/** How long the app starts on a saved sign-in when Google cannot be reached, counted from the last check with Google. */
const OFFLINE_GRACE_MS = 7 * 24 * 60 * 60 * 1000;

/** How long a request to Google's token endpoint may take before the app gives up on it (an `AuthError` `network`). */
const REQUEST_TIMEOUT_MS = 15000;

/** Google's OAuth endpoints: the page the browser opens and the endpoint the app swaps the code at. */
const GOOGLE = {
  authUrl: 'https://accounts.google.com/o/oauth2/v2/auth',
  tokenUrl: 'https://oauth2.googleapis.com/token',
};

/**
 * Why a sign-in did not work. `code` is one of:
 *   config    the settings file is missing or wrong
 *   claims    the answer is not the one asked for: an ID token that fails the check (issuer, audience, expiry, nonce,
 *             unverified email), or an answer without an ID token (or, at the login, without a refresh token)
 *   domain    the account is not in one of the company domains
 *   denied    the person said no (or closed) in the browser
 *   timeout   no answer from the browser in time
 *   rejected  Google refused the code or the saved sign-in (a 4xx answer other than 408 and 429)
 *   network   Google could not be reached, did not answer in time, or answered 5xx, 408 (timeout) or 429 (too many requests):
 *             trying again later can work, so this is not a reason to forget a saved sign-in
 * `message` never holds the client secret, a token, the sign-in code or an email.
 */
class AuthError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'AuthError';
    this.code = code;
  }
}

/**
 * The settings file (JSON): the OAuth client and the company domains. The domains come back in lower case.
 * Messages leave out what the file holds (a JSON parse error would quote the secret).
 */
function loadConfig(file) {
  let data;
  try {
    data = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (err) {
    const why = err instanceof SyntaxError ? 'is not JSON' : `cannot be read (${err.code || 'error'})`;
    throw new AuthError('config', `The sign-in settings file ${why}: ${file}`);
  }
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    throw new AuthError('config', `The sign-in settings file is not a JSON object: ${file}`);
  }
  for (const name of ['clientId', 'clientSecret']) {
    if (typeof data[name] !== 'string' || data[name] === '') {
      throw new AuthError('config', `The sign-in settings need "${name}" as a non-empty string: ${file}`);
    }
  }
  const { domains } = data;
  if (
    !Array.isArray(domains) || domains.length === 0 ||
    !domains.every((domain) => typeof domain === 'string' && domain.trim() !== '')
  ) {
    throw new AuthError('config', `The sign-in settings need "domains" as a list of domain names: ${file}`);
  }
  return {
    clientId: data.clientId,
    clientSecret: data.clientSecret,
    domains: domains.map((domain) => domain.trim().toLowerCase()),
  };
}

/**
 * Whether the app asks for a sign-in. A packaged app asks unless the build flags (`readBuildFlags`, written by
 * `build.sh --no-login` into the app) say exactly `login: false`: no environment variable and no other flags value turns it
 * off, so a missing, broken or odd flags file keeps the sign-in. A dev run asks only with AVATAR_APP_LOGIN=1 and ignores
 * the flags.
 */
function loginRequired(packaged, env, buildFlags) {
  if (!packaged) return env.AVATAR_APP_LOGIN === '1';
  return !(buildFlags !== null && typeof buildFlags === 'object' && !Array.isArray(buildFlags) && buildFlags.login === false);
}

/** The build flags file (JSON object, `{"login": false}` in a build made with `--no-login`); null when it cannot be read or is no JSON object. */
function readBuildFlags(file) {
  try {
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    return typeof data === 'object' && data !== null && !Array.isArray(data) ? data : null;
  } catch {
    return null;
  }
}

const ISSUERS = ['https://accounts.google.com', 'accounts.google.com'];

/** The claims of an ID token (its middle part, base64url JSON). The signature is not checked. */
function claimsOf(idToken) {
  const parts = typeof idToken === 'string' ? idToken.split('.') : [];
  if (parts.length !== 3) throw new AuthError('claims', 'The ID token does not have three parts.');
  let claims;
  try {
    claims = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
  } catch {
    throw new AuthError('claims', 'The ID token\'s payload is not JSON.');
  }
  if (typeof claims !== 'object' || claims === null || Array.isArray(claims)) {
    throw new AuthError('claims', 'The ID token\'s payload is not a JSON object.');
  }
  return claims;
}

/**
 * Checks an ID token and gives the signed-in `{ email }`. The token comes straight from Google's token endpoint over TLS,
 * so the signature is not checked. It has to be the one asked for (`iss`, `aud`, `exp` in seconds against `now` in
 * milliseconds, and `nonce` when one is given), the email has to be verified, and both `hd` and the email's domain
 * (what follows the last `@`) have to be in `domains` (compared in lower case). Throws an AuthError (`claims` or `domain`)
 * for a token that does not pass. Options that are missing or of the wrong kind (no `now`, an empty `clientId`, `domains`
 * that is not a list of names) are the caller's bug and throw a TypeError before any claim is read: they never pass.
 */
function checkIdToken(idToken, options) {
  if (typeof options !== 'object' || options === null) throw new TypeError('checkIdToken needs its options.');
  const { clientId, domains, nonce, now } = options;
  if (typeof now !== 'number' || !Number.isFinite(now)) throw new TypeError('checkIdToken needs `now` as a finite number (ms).');
  if (typeof clientId !== 'string' || clientId === '') throw new TypeError('checkIdToken needs `clientId` as a non-empty string.');
  if (!Array.isArray(domains) || domains.length === 0 || !domains.every((domain) => typeof domain === 'string' && domain !== '')) {
    throw new TypeError('checkIdToken needs `domains` as a non-empty list of domain names.');
  }
  const claims = claimsOf(idToken);
  if (!ISSUERS.includes(claims.iss)) throw new AuthError('claims', 'The ID token is not from Google.');
  if (claims.aud !== clientId) throw new AuthError('claims', 'The ID token is for another client.');
  if (typeof claims.exp !== 'number' || claims.exp * 1000 <= now) {
    throw new AuthError('claims', 'The ID token has expired.');
  }
  if (nonce !== undefined && claims.nonce !== nonce) throw new AuthError('claims', 'The ID token\'s nonce does not match.');
  if (typeof claims.email !== 'string' || claims.email === '') {
    throw new AuthError('claims', 'The ID token has no email.');
  }
  if (claims.email_verified !== true) throw new AuthError('claims', 'The ID token\'s email is not verified.');

  const allowed = domains.map((domain) => domain.toLowerCase());
  const at = claims.email.lastIndexOf('@');
  const emailDomain = at === -1 ? '' : claims.email.slice(at + 1).toLowerCase();
  const hd = typeof claims.hd === 'string' ? claims.hd.toLowerCase() : '';
  if (!allowed.includes(hd) || !allowed.includes(emailDomain)) {
    throw new AuthError('domain', 'This Google account is not in a company domain.');
  }
  return { email: claims.email };
}

const CALLBACK_PATH = '/oauth2/callback';

/**
 * The random values of one login: the PKCE verifier and its challenge (the SHA-256 of the verifier, RFC 7636 S256), the
 * `state` and the `nonce`, all base64url. `randomBytes` (default: crypto's) is for tests.
 */
function createPkce(randomBytes = crypto.randomBytes) {
  const verifier = randomBytes(32).toString('base64url');
  return {
    verifier,
    challenge: crypto.createHash('sha256').update(verifier).digest('base64url'),
    state: randomBytes(16).toString('base64url'),
    nonce: randomBytes(16).toString('base64url'),
  };
}

/**
 * The address the browser opens to sign in (the authorization code flow with PKCE). `hd` (a hint that limits Google's
 * sign-in page to that domain) is set only for a single company domain. It is only a hint: the check of the ID token is
 * what keeps other accounts out.
 */
function loginUrl({ config, redirectUri, pkce, endpoints = GOOGLE }) {
  const params = {
    client_id: config.clientId,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: 'openid email',
    code_challenge: pkce.challenge,
    code_challenge_method: 'S256',
    state: pkce.state,
    nonce: pkce.nonce,
    access_type: 'offline',
    prompt: 'consent select_account',
  };
  if (config.domains.length === 1) params.hd = config.domains[0];
  const url = new URL(endpoints.authUrl);
  for (const [name, value] of Object.entries(params)) url.searchParams.set(name, value);
  return url.toString();
}

/**
 * Posts `form` to the token endpoint and gives its JSON answer, which has an `id_token`. `signal` (an AbortSignal) is given to
 * `fetch`: when it aborts, the request fails. Fails with an AuthError: `network` (the request throws or is aborted, or a 5xx,
 * 408 or 429 answer), `rejected` (another answer that is not 2xx) or `claims` (a 2xx answer that is not a JSON object with an
 * `id_token`). The messages hold nothing of the form or the answer. Only what `fetch` itself throws is "network": a `fetch`
 * that is not a function (the caller's bug) is a TypeError.
 */
async function requestTokens(fetch, endpoints, form, signal) {
  if (typeof fetch !== 'function') throw new TypeError('The token request needs `fetch` as a function.');
  const { tokenUrl } = endpoints;
  const init = {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams(form).toString(),
    signal,
  };
  let response;
  try {
    response = await fetch(tokenUrl, init);
  } catch {
    throw new AuthError('network', 'Google could not be reached.');
  }
  const retryable = response.status >= 500 || response.status === 408 || response.status === 429;
  if (retryable) throw new AuthError('network', `Google's token endpoint answered ${response.status}.`);
  if (!response.ok) throw new AuthError('rejected', `Google's token endpoint refused the request (${response.status}).`);
  let answer;
  try {
    answer = await response.json();
  } catch {
    throw new AuthError('claims', 'Google\'s token answer is not JSON.');
  }
  if (typeof answer !== 'object' || answer === null || typeof answer.id_token !== 'string') {
    throw new AuthError('claims', 'Google\'s token answer has no ID token.');
  }
  return answer;
}

/**
 * Swaps the code the browser brought back for the tokens, and checks the ID token (with this login's nonce).
 * Gives `{ refreshToken, email, verifiedAt }`; `verifiedAt` is `now()` at the moment the ID token was accepted.
 */
async function exchangeCode({ config, code, redirectUri, pkce, fetch, now, endpoints, signal }) {
  const answer = await requestTokens(fetch, endpoints, {
    grant_type: 'authorization_code',
    code,
    client_id: config.clientId,
    client_secret: config.clientSecret,
    redirect_uri: redirectUri,
    code_verifier: pkce.verifier,
  }, signal);
  const verifiedAt = now();
  const { email } = checkIdToken(answer.id_token, {
    clientId: config.clientId,
    domains: config.domains,
    nonce: pkce.nonce,
    now: verifiedAt,
  });
  if (typeof answer.refresh_token !== 'string' || answer.refresh_token === '') {
    throw new AuthError('claims', 'Google\'s token answer has no refresh token.');
  }
  return { refreshToken: answer.refresh_token, email, verifiedAt };
}

const BROWSER_PAGES = {
  done: '로그인되었습니다. Avatar Studio로 돌아가세요.',
  failed: '로그인하지 못했습니다. Avatar Studio로 돌아가 다시 시도하세요.',
  notFound: '찾을 수 없습니다.',
  badRequest: '요청이 올바르지 않습니다.',
};

/**
 * Answers the browser with a small page of fixed text (nothing of the request goes into it).
 * `then` runs when the answer is out or the connection is gone: at once when the browser has already gone away (a closed tab:
 * its 'close' event has passed, a listener would never be called), else on 'close' (after the page is flushed).
 */
function answerBrowser(res, status, text, then) {
  if (res.destroyed || !res.socket || res.socket.destroyed) {
    if (then) then();
    return;
  }
  const page = `<!doctype html><meta charset="utf-8"><title>Avatar Studio</title><p>${text}</p>`;
  res.writeHead(status, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Length': Buffer.byteLength(page),
    'Cache-Control': 'no-store',
    Connection: 'close',
  });
  if (then) res.once('close', then);
  res.end(page);
}

/**
 * Signs in through the browser. Opens the login address with `openBrowser(url)` (once, when the port is listening), waits
 * for the browser to come back to http://127.0.0.1:<port>/oauth2/callback (a port the system picks, on the loopback only),
 * swaps the code for the tokens and checks the ID token. Gives `{ refreshToken, email, verifiedAt }`.
 * Rejects with an AuthError: `denied` (the browser came back without a code, e.g. access_denied), `timeout` (no answer in
 * `timeoutMs`), `rejected` / `network` / `claims` / `domain` (see requestTokens and checkIdToken). A failure of `openBrowser`
 * or of the port rejects with that error as it is. A callback with another path or another `state` is answered (404, 400) and the
 * wait goes on. The port is closed, the timer stopped and a token request still running aborted when the promise settles
 * (the timer runs during the swap too: a hung swap ends as `timeout`). `randomBytes` is for tests.
 */
function loginWithBrowser({ config, openBrowser, fetch, now, endpoints = GOOGLE, timeoutMs = 300000, randomBytes }) {
  const pkce = createPkce(randomBytes);
  return new Promise((resolve, reject) => {
    const server = http.createServer();
    let redirectUri = '';
    let taken = false;
    let finished = false;
    let timer = null;
    const swapping = new AbortController();

    /**
     * Ends the login once: stops the timer, aborts a token request still running, closes the port and the connections,
     * then settles.
     */
    function finish(settle, value) {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      swapping.abort();
      server.close(() => settle(value));
      server.closeAllConnections();
    }
    const fail = (err) => finish(reject, err);

    server.on('error', fail);
    server.on('request', (req, res) => {
      // (new URL(req.url) would throw on some request lines)
      const query = req.url.indexOf('?');
      const pathname = query === -1 ? req.url : req.url.slice(0, query);
      const params = new URLSearchParams(query === -1 ? '' : req.url.slice(query + 1));
      if (pathname !== CALLBACK_PATH) return answerBrowser(res, 404, BROWSER_PAGES.notFound);
      if (taken || params.get('state') !== pkce.state) return answerBrowser(res, 400, BROWSER_PAGES.badRequest);
      taken = true;
      const code = params.get('code');
      if (params.has('error') || !code) {
        const denied = new AuthError('denied', 'The browser did not bring back a sign-in code.');
        return answerBrowser(res, 400, BROWSER_PAGES.failed, () => fail(denied));
      }
      exchangeCode({ config, code, redirectUri, pkce, fetch, now, endpoints, signal: swapping.signal }).then(
        (result) => answerBrowser(res, 200, BROWSER_PAGES.done, () => finish(resolve, result)),
        (err) => answerBrowser(res, 400, BROWSER_PAGES.failed, () => fail(err)),
      );
    });

    timer = setTimeout(() => fail(new AuthError('timeout', 'No answer came back from the browser in time.')), timeoutMs);
    server.listen(0, '127.0.0.1', () => {
      redirectUri = `http://127.0.0.1:${server.address().port}${CALLBACK_PATH}`;
      try {
        // A promise from openBrowser is looked at for its failure only.
        Promise.resolve(openBrowser(loginUrl({ config, redirectUri, pkce, endpoints }))).catch(fail);
      } catch (err) {
        fail(err);
      }
    });
  });
}

/**
 * Asks Google whether the saved sign-in (`refreshToken`) still works and checks the new ID token (no nonce: none was asked
 * for). Gives `{ email, verifiedAt }`; `verifiedAt` is `now()` at the moment the ID token was accepted. Rejects with an
 * AuthError: `rejected` (Google refuses the saved sign-in: sign in again), `network` (Google cannot be reached, answers 5xx,
 * 408 or 429, or does not answer in `requestTimeoutMs`), `claims` or `domain` (the token does not pass).
 */
async function refreshLogin({ config, refreshToken, fetch, now, endpoints = GOOGLE, requestTimeoutMs = REQUEST_TIMEOUT_MS }) {
  const answer = await requestTokens(fetch, endpoints, {
    grant_type: 'refresh_token',
    client_id: config.clientId,
    client_secret: config.clientSecret,
    refresh_token: refreshToken,
  }, AbortSignal.timeout(requestTimeoutMs));
  const verifiedAt = now();
  const { email } = checkIdToken(answer.id_token, { clientId: config.clientId, domains: config.domains, now: verifiedAt });
  return { email, verifiedAt };
}

/** Whether `state` is what the store keeps: a non-empty refresh token, the email and the time of the last check (ms). */
function isSavedLogin(state) {
  return (
    typeof state === 'object' && state !== null &&
    typeof state.refreshToken === 'string' && state.refreshToken !== '' &&
    typeof state.email === 'string' &&
    typeof state.lastVerifiedAt === 'number' && Number.isFinite(state.lastVerifiedAt)
  );
}

/**
 * The saved sign-in: `{ refreshToken, email, lastVerifiedAt }` (nothing else) as JSON in `file`, encrypted by `safeStorage`
 * (Electron's, the macOS keychain: `isEncryptionAvailable()`, `encryptString(text) -> Buffer`, `decryptString(buffer) -> text`).
 * `canPersist` is `isEncryptionAvailable()` at the moment the store is created. When it is false `save` writes nothing and
 * `load` gives null, so the person signs in at every start.
 * `load()` gives the saved sign-in, or null for a file that cannot be used (missing, unreadable, not decryptable, not JSON,
 * wrong shape): it never throws. `save(state)` keeps the three fields only (a `state` without them is a TypeError): it writes a
 * new temp file next to `file` (mode 0600) and renames it over `file`; a save that fails throws and leaves no temp file.
 * `clear()` removes the file (no error when there is none).
 */
function createStore({ file, safeStorage }) {
  const canPersist = safeStorage.isEncryptionAvailable();
  return {
    canPersist,
    load() {
      if (!canPersist) return null;
      try {
        const state = JSON.parse(safeStorage.decryptString(fs.readFileSync(file)));
        if (!isSavedLogin(state)) return null;
        return { refreshToken: state.refreshToken, email: state.email, lastVerifiedAt: state.lastVerifiedAt };
      } catch {
        return null;
      }
    },
    save(state) {
      if (!isSavedLogin(state)) throw new TypeError('The store saves { refreshToken, email, lastVerifiedAt } of the right kind.');
      if (!canPersist) return;
      const { refreshToken, email, lastVerifiedAt } = state;
      const text = JSON.stringify({ refreshToken, email, lastVerifiedAt });
      // A temp file of its own: a name no other save or leftover has, and 'wx' fails rather than reuse a file (keeping its mode).
      const temp = `${file}.${process.pid}.${crypto.randomBytes(6).toString('hex')}.tmp`;
      fs.mkdirSync(path.dirname(file), { recursive: true });
      try {
        fs.writeFileSync(temp, safeStorage.encryptString(text), { mode: 0o600, flag: 'wx' });
        fs.renameSync(temp, file);
      } catch (err) {
        fs.rmSync(temp, { force: true });
        throw err;
      }
    },
    clear() {
      fs.rmSync(file, { force: true });
    },
  };
}

/** The start when Google cannot be reached: the saved sign-in counts for 0 to OFFLINE_GRACE_MS after its last check. */
function offlineStart(saved, now, log) {
  const current = now();
  if (!Number.isFinite(current)) throw new TypeError('startupCheck needs `now` to give a finite number (ms).');
  const age = current - saved.lastVerifiedAt;
  if (age >= 0 && age <= OFFLINE_GRACE_MS) {
    log('startup: grace');
    return { state: 'ok', email: saved.email };
  }
  log('startup: offline');
  return { state: 'offline' };
}

/**
 * The check when the app starts: asks Google whether the saved sign-in still works (`refreshLogin`). Gives
 *   { state: 'ok', email }          the sign-in works and is saved again with the time of this check; or Google cannot be
 *                                   reached and the last check is at most OFFLINE_GRACE_MS ago (the saved email, no new save)
 *   { state: 'login', reason }      the person has to sign in: `none` (nothing saved), or `rejected` / `domain` / `claims`
 *                                   (Google or the ID token says no: the saved sign-in is erased first)
 *   { state: 'offline' }            Google cannot be reached and the last check is older than the grace, or later than now
 *                                   (a clock set back); the saved sign-in is kept
 * `now` is a function that gives milliseconds. `log(line)` gets one line per start, `startup: <result>` with the result one of
 * none, ok, rejected, domain, claims, grace (an offline start inside the grace), offline and save failed (the sign-in is
 * confirmed, `ok` is given, but the store could not save it): never a token, an email or an error text.
 * Any other error (a TypeError from a bad `now` or `fetch`, or from `save`, is the caller's bug) is thrown as it is, the store
 * left as it was.
 */
async function startupCheck({ config, store, fetch, now, endpoints = GOOGLE, log = () => {} }) {
  const saved = store.load();
  if (!saved) {
    log('startup: none');
    return { state: 'login', reason: 'none' };
  }
  let verified;
  try {
    verified = await refreshLogin({ config, refreshToken: saved.refreshToken, fetch, now, endpoints });
  } catch (err) {
    if (err instanceof AuthError && err.code === 'network') return offlineStart(saved, now, log);
    if (err instanceof AuthError && ['rejected', 'domain', 'claims'].includes(err.code)) {
      store.clear();
      log(`startup: ${err.code}`);
      return { state: 'login', reason: err.code };
    }
    throw err;
  }
  try {
    store.save({ refreshToken: saved.refreshToken, email: verified.email, lastVerifiedAt: verified.verifiedAt });
  } catch (err) {
    // The sign-in is confirmed: a disk problem only means the next start asks Google again.
    // The error's text may hold paths, so it is not logged.
    if (err instanceof TypeError) throw err;
    log('startup: save failed');
    return { state: 'ok', email: verified.email };
  }
  log('startup: ok');
  return { state: 'ok', email: verified.email };
}

module.exports = {
  OFFLINE_GRACE_MS, REQUEST_TIMEOUT_MS, GOOGLE, AuthError, loadConfig, loginRequired, readBuildFlags, checkIdToken,
  createPkce, loginUrl, loginWithBrowser, refreshLogin, createStore, startupCheck,
};
