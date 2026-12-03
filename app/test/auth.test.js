'use strict';
// npm test (node --test test/*.test.js): the plain functions of auth.js (no Electron, no network here).
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { once } = require('node:events');
const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');

const auth = require('../auth');
const { idToken, startFakeGoogle } = require('./helpers');

const SECRET = 'GOCSPX-test-secret-value';

/** Writes `text` to a new file in a temp folder and returns its path. */
function tempFile(text) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'avatar-auth-'));
  const file = path.join(dir, 'auth.json');
  fs.writeFileSync(file, text);
  return file;
}

const goodConfig = { clientId: 'id.apps.googleusercontent.com', clientSecret: SECRET, domains: ['Example.COM'] };

/** The check of an AuthError with `code` and a message that holds none of `hidden`. */
function isAuthError(code, hidden) {
  return (err) => {
    assert.ok(err instanceof auth.AuthError, `AuthError expected, got ${err}`);
    assert.equal(err.name, 'AuthError');
    assert.equal(err.code, code);
    for (const text of hidden) assert.ok(!err.message.includes(text), `message holds "${text}": ${err.message}`);
    return true;
  };
}

/** Asserts `fn` throws an AuthError with `code` and a message that holds none of `hidden`. */
function throwsAuth(fn, code, hidden = []) {
  assert.throws(fn, isAuthError(code, hidden));
}

/** Asserts `promise` rejects with an AuthError with `code` and a message that holds none of `hidden`. */
function rejectsAuth(promise, code, hidden = []) {
  return assert.rejects(promise, isAuthError(code, hidden));
}

test('constants: the offline grace is 7 days, a token request times out after 15 s, the Google endpoints are the v2 auth page and the token endpoint', () => {
  assert.equal(auth.OFFLINE_GRACE_MS, 7 * 24 * 60 * 60 * 1000);
  assert.equal(auth.REQUEST_TIMEOUT_MS, 15000);
  assert.deepEqual(auth.GOOGLE, {
    authUrl: 'https://accounts.google.com/o/oauth2/v2/auth',
    tokenUrl: 'https://oauth2.googleapis.com/token',
  });
});

test('loadConfig: a good file gives the client and the domains in lower case', () => {
  const config = auth.loadConfig(tempFile(JSON.stringify(goodConfig)));
  assert.deepEqual(config, { clientId: goodConfig.clientId, clientSecret: SECRET, domains: ['example.com'] });
});

test('loadConfig: a missing file is a config error', () => {
  const file = path.join(os.tmpdir(), 'avatar-auth-missing', 'auth.json');
  throwsAuth(() => auth.loadConfig(file), 'config');
});

test('loadConfig: a file that is not JSON is a config error without the secret in the message', () => {
  throwsAuth(() => auth.loadConfig(tempFile(`{"clientSecret": "${SECRET}"`)), 'config', [SECRET]);
});

test('loadConfig: a JSON value that is not an object is a config error', () => {
  throwsAuth(() => auth.loadConfig(tempFile('null')), 'config');
  throwsAuth(() => auth.loadConfig(tempFile('[]')), 'config');
});

test('loadConfig: domains that are empty, not a list or hold a blank are config errors without the secret', () => {
  for (const domains of [[], 'example.com', undefined, [''], ['example.com', 3]]) {
    const file = tempFile(JSON.stringify({ ...goodConfig, domains }));
    throwsAuth(() => auth.loadConfig(file), 'config', [SECRET]);
  }
});

test('loadConfig: a clientId that is not a string or an empty clientSecret is a config error without the secret', () => {
  for (const bad of [{ clientId: 5 }, { clientId: '' }, { clientSecret: '' }, { clientSecret: 7 }]) {
    const file = tempFile(JSON.stringify({ ...goodConfig, ...bad }));
    throwsAuth(() => auth.loadConfig(file), 'config', [SECRET]);
  }
});

test('loginRequired: a packaged app always asks, a dev run only when AVATAR_APP_LOGIN is 1', () => {
  assert.equal(auth.loginRequired(true, {}), true);
  assert.equal(auth.loginRequired(true, { AVATAR_APP_LOGIN: '0' }), true);
  assert.equal(auth.loginRequired(true, { AVATAR_APP_LOGIN: 'off' }), true);
  assert.equal(auth.loginRequired(false, {}), false);
  assert.equal(auth.loginRequired(false, { AVATAR_APP_LOGIN: '1' }), true);
  assert.equal(auth.loginRequired(false, { AVATAR_APP_LOGIN: '0' }), false);
});

test('loginRequired: a packaged app is without the sign-in only when its build flags say login is false', () => {
  assert.equal(auth.loginRequired(true, {}, { login: false }), false);
  assert.equal(auth.loginRequired(true, { AVATAR_APP_LOGIN: '1' }, { login: false }), false);
  assert.equal(auth.loginRequired(true, {}, { login: true }), true);
  // anything but exactly `login: false` keeps the sign-in: a missing, broken or odd flags file never turns it off
  for (const flags of [undefined, null, {}, [], 'false', 0, false, { login: 'false' }, { login: 0 }, { login: null }, { login: [false] }, { Login: false }]) {
    assert.equal(auth.loginRequired(true, {}, flags), true, `flags ${JSON.stringify(flags)}`);
  }
  // a dev run goes by AVATAR_APP_LOGIN alone: the build flags are not read there
  assert.equal(auth.loginRequired(false, {}, { login: true }), false);
  assert.equal(auth.loginRequired(false, { AVATAR_APP_LOGIN: '1' }, { login: false }), true);
});

test('readBuildFlags: the JSON object of the flags file, null for a missing, unreadable or odd one', () => {
  assert.deepEqual(auth.readBuildFlags(tempFile('{"login": false}')), { login: false });
  assert.deepEqual(auth.readBuildFlags(tempFile('{"login": true}\n')), { login: true });
  assert.equal(auth.readBuildFlags(path.join(os.tmpdir(), 'avatar-auth-no-such-folder', 'build-flags.json')), null);
  assert.equal(auth.readBuildFlags(fs.mkdtempSync(path.join(os.tmpdir(), 'avatar-auth-'))), null);  // a folder
  for (const text of ['', 'not json', '{"login": false', '[]', '[{"login": false}]', 'null', 'false', '"login"', '7']) {
    assert.equal(auth.readBuildFlags(tempFile(text)), null, `file ${JSON.stringify(text)}`);
  }
});

const NOW = Date.UTC(2026, 11, 1, 9, 0, 0);
const CLIENT_ID = 'id.apps.googleusercontent.com';
const baseClaims = () => ({
  iss: 'https://accounts.google.com',
  aud: CLIENT_ID,
  exp: NOW / 1000 + 3600,
  email: 'a@example.com',
  email_verified: true,
  hd: 'example.com',
});
/** checkIdToken on a token of the base claims changed by `claims` (a key set to undefined is left out). */
function check(claims, options = {}) {
  const token = idToken({ ...baseClaims(), ...claims });
  return auth.checkIdToken(token, { clientId: CLIENT_ID, domains: ['example.com'], now: NOW, ...options });
}

test('checkIdToken: the base claims give the email', () => {
  assert.deepEqual(check({}), { email: 'a@example.com' });
});

test('checkIdToken: an issuer without https is fine too', () => {
  assert.deepEqual(check({ iss: 'accounts.google.com' }), { email: 'a@example.com' });
});

test('checkIdToken: a second domain of the list passes when hd and the email are in it', () => {
  const options = { domains: ['example.com', 'second.org'] };
  assert.deepEqual(check({ hd: 'second.org', email: 'b@second.org' }, options), { email: 'b@second.org' });
});

test('checkIdToken: domains are compared in lower case', () => {
  assert.deepEqual(check({ hd: 'Example.com', email: 'A@EXAMPLE.com' }), { email: 'A@EXAMPLE.com' });
  assert.deepEqual(check({}, { domains: ['EXAMPLE.com'] }), { email: 'a@example.com' });
});

test('checkIdToken: the email domain is what follows the last @', () => {
  assert.deepEqual(check({ email: 'a@b@example.com' }), { email: 'a@b@example.com' });
  throwsAuth(() => check({ email: 'example.com@other.com' }), 'domain');
  throwsAuth(() => check({ email: 'example.com' }), 'domain'); // (no @: no domain at all)
});

test('checkIdToken: without a nonce option the nonce claim is not looked at', () => {
  assert.deepEqual(check({ nonce: 'anything' }), { email: 'a@example.com' });
  assert.deepEqual(check({}), { email: 'a@example.com' });
});

test('checkIdToken: a given nonce has to match', () => {
  assert.deepEqual(check({ nonce: 'n-1' }, { nonce: 'n-1' }), { email: 'a@example.com' });
  throwsAuth(() => check({ nonce: 'n-2' }, { nonce: 'n-1' }), 'claims');
  throwsAuth(() => check({}, { nonce: 'n-1' }), 'claims');
});

test('checkIdToken: another issuer, audience or an expired token is a claims error', () => {
  throwsAuth(() => check({ iss: 'https://evil.example.com' }), 'claims');
  throwsAuth(() => check({ iss: undefined }), 'claims');
  throwsAuth(() => check({ aud: 'other-client' }), 'claims');
  throwsAuth(() => check({ aud: undefined }), 'claims');
  throwsAuth(() => check({ exp: NOW / 1000 - 1 }), 'claims');
  throwsAuth(() => check({ exp: NOW / 1000 }), 'claims');
  throwsAuth(() => check({ exp: undefined }), 'claims');
});

test('checkIdToken: an email that is not verified or missing is a claims error', () => {
  throwsAuth(() => check({ email_verified: false }), 'claims');
  throwsAuth(() => check({ email_verified: undefined }), 'claims');
  throwsAuth(() => check({ email: undefined }), 'claims'); // (no email claim at all: not the token we asked for)
});

test('checkIdToken: a token of not three parts or a payload that is not JSON is a claims error', () => {
  const options = { clientId: CLIENT_ID, domains: ['example.com'], now: NOW };
  const payload = idToken(baseClaims()).split('.')[1];
  throwsAuth(() => auth.checkIdToken(`a.${payload}`, options), 'claims');
  throwsAuth(() => auth.checkIdToken(`a.${payload}.c.d`, options), 'claims');
  throwsAuth(() => auth.checkIdToken('', options), 'claims');
  throwsAuth(() => auth.checkIdToken(`a.${Buffer.from('not json').toString('base64url')}.c`, options), 'claims');
  throwsAuth(() => auth.checkIdToken(`a.${Buffer.from('[1]').toString('base64url')}.c`, options), 'claims');
});

test('checkIdToken: no hd (a personal account), another hd or an email of another domain is a domain error', () => {
  throwsAuth(() => check({ hd: undefined, email: 'a@gmail.com' }), 'domain');
  throwsAuth(() => check({ hd: 'other.com' }), 'domain');
  throwsAuth(() => check({ email: 'a@other.com' }), 'domain');
});

test('checkIdToken: an error message holds neither the token nor the email', () => {
  const token = idToken({ ...baseClaims(), hd: 'other.com' });
  assert.throws(
    () => auth.checkIdToken(token, { clientId: CLIENT_ID, domains: ['example.com'], now: NOW }),
    (err) => !err.message.includes(token) && !err.message.includes('a@example.com'),
  );
});

/** Asserts `fn` throws a TypeError that is not an AuthError (a caller bug is not a sign-in outcome). */
function throwsCallerBug(fn) {
  assert.throws(fn, (err) => err instanceof TypeError && !(err instanceof auth.AuthError));
}

test('checkIdToken: without a usable now it throws a TypeError, an expired token does not pass', () => {
  const expired = idToken({ ...baseClaims(), exp: 1 });
  const options = { clientId: CLIENT_ID, domains: ['example.com'] };
  throwsCallerBug(() => auth.checkIdToken(expired, options));
  throwsCallerBug(() => auth.checkIdToken(expired, { ...options, now: undefined }));
  for (const now of [NaN, Infinity, '123', null]) {
    throwsCallerBug(() => auth.checkIdToken(expired, { ...options, now }));
    throwsCallerBug(() => check({}, { now }));
  }
});

test('checkIdToken: a clientId that is not a non-empty string throws a TypeError, even for a token without aud', () => {
  for (const clientId of [undefined, '', 5, null]) {
    throwsCallerBug(() => check({}, { clientId }));
    throwsCallerBug(() => check({ aud: undefined }, { clientId }));
  }
});

test('checkIdToken: domains that are not a non-empty list of names throw a TypeError', () => {
  for (const domains of [undefined, 'example.com', [], [''], ['example.com', 3], null]) {
    throwsCallerBug(() => check({}, { domains }));
  }
});

test('checkIdToken: the options themselves have to be there', () => {
  const token = idToken(baseClaims());
  throwsCallerBug(() => auth.checkIdToken(token));
  throwsCallerBug(() => auth.checkIdToken(token, null));
});

// --- The OAuth requests: PKCE, the login address, the refresh, and the browser login (against a fake Google on 127.0.0.1) ---

const config = { clientId: CLIENT_ID, clientSecret: SECRET, domains: ['example.com'] };
const REDIRECT_URI = 'http://127.0.0.1:5555/oauth2/callback';
const ENDPOINTS = { authUrl: 'http://127.0.0.1:1/auth', tokenUrl: 'http://127.0.0.1:1/token' };
const REFRESH_TOKEN = 'rt-secret-1';
// What an error message must not hold: the secret, the tokens, the auth code and the emails.
const HIDDEN = [SECRET, REFRESH_TOKEN, 'rt-1', 'c1', 'a@example.com', 'a@other.com'];

test('createPkce: the challenge is the SHA-256 of the verifier, both in base64url', () => {
  const pkce = auth.createPkce();
  assert.match(pkce.verifier, /^[A-Za-z0-9_-]{43,128}$/);
  assert.equal(pkce.challenge, crypto.createHash('sha256').update(pkce.verifier).digest('base64url'));
  assert.match(pkce.state, /^[A-Za-z0-9_-]{16,}$/);
  assert.match(pkce.nonce, /^[A-Za-z0-9_-]{16,}$/);
});

test('createPkce: every call gives new verifier, state and nonce', () => {
  const first = auth.createPkce();
  const second = auth.createPkce();
  for (const name of ['verifier', 'challenge', 'state', 'nonce']) assert.notEqual(first[name], second[name], name);
  assert.notEqual(first.state, first.nonce);
});

test('createPkce: the random bytes come from the given function', () => {
  const counting = () => {
    let count = 0;
    return (size) => Buffer.alloc(size, ++count);
  };
  assert.deepEqual(auth.createPkce(counting()), auth.createPkce(counting()));
});

test('loginUrl: it has the parameters of the code flow with PKCE, and hd for a single domain', () => {
  const pkce = auth.createPkce();
  const url = new URL(auth.loginUrl({ config, redirectUri: REDIRECT_URI, pkce }));
  assert.equal(url.origin + url.pathname, auth.GOOGLE.authUrl);
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    client_id: CLIENT_ID,
    redirect_uri: REDIRECT_URI,
    response_type: 'code',
    scope: 'openid email',
    code_challenge: pkce.challenge,
    code_challenge_method: 'S256',
    state: pkce.state,
    nonce: pkce.nonce,
    access_type: 'offline',
    prompt: 'consent select_account',
    hd: 'example.com',
  });
});

test('loginUrl: with two domains there is no hd', () => {
  const pkce = auth.createPkce();
  const two = { ...config, domains: ['example.com', 'second.org'] };
  const url = new URL(auth.loginUrl({ config: two, redirectUri: REDIRECT_URI, pkce }));
  assert.equal(url.searchParams.has('hd'), false);
  assert.equal(url.searchParams.get('client_id'), CLIENT_ID);
});

test('loginUrl: it starts from the given auth address', () => {
  const pkce = auth.createPkce();
  const url = auth.loginUrl({ config, redirectUri: REDIRECT_URI, pkce, endpoints: ENDPOINTS });
  assert.ok(url.startsWith(`${ENDPOINTS.authUrl}?`), url);
});

/** `promise`, or a failure when it has not settled after `ms` (a request or login that hangs fails its test instead of hanging the run). */
function within(ms, promise) {
  let timer;
  const late = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error(`not settled after ${ms} ms`)), ms);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

/**
 * A `fetch` that never answers by itself: it fails only when the `signal` it is given aborts (with the signal's reason, as a
 * real fetch does). `signals` has the signal of every call. Without a signal it just hangs.
 */
function hangingFetch() {
  const signals = [];
  const fetch = (url, init) =>
    new Promise((resolve, reject) => {
      const { signal } = init;
      signals.push(signal);
      if (signal?.aborted) reject(signal.reason);
      else signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
  fetch.signals = signals;
  return fetch;
}

/** A `fetch` that answers every call with `answer()` (a function that throws makes the fetch throw) and keeps the calls. */
function fakeFetch(answer) {
  const calls = [];
  const fetch = async (url, init) => {
    calls.push({ url, init });
    return answer();
  };
  fetch.calls = calls;
  return fetch;
}
const answer = (status, body) => new Response(JSON.stringify(body), { status });
const goodAnswer = () => answer(200, { id_token: idToken(baseClaims()) });

/** refreshLogin with the fake clock, the fake endpoints and the good settings, changed by `options`. */
function refresh(fetch, options = {}) {
  return auth.refreshLogin({ config, refreshToken: REFRESH_TOKEN, fetch, now: () => NOW, endpoints: ENDPOINTS, ...options });
}

test('refreshLogin: a good answer gives the email and the time of the check, from a form POST with the refresh token', async () => {
  const fetch = fakeFetch(goodAnswer);
  assert.deepEqual(await refresh(fetch, { now: () => NOW + 1234 }), { email: 'a@example.com', verifiedAt: NOW + 1234 });
  assert.equal(fetch.calls.length, 1);
  const { url, init } = fetch.calls[0];
  assert.equal(url, ENDPOINTS.tokenUrl);
  assert.equal(init.method, 'POST');
  assert.equal(init.headers['Content-Type'], 'application/x-www-form-urlencoded');
  assert.deepEqual(Object.fromEntries(new URLSearchParams(init.body)), {
    grant_type: 'refresh_token',
    client_id: CLIENT_ID,
    client_secret: SECRET,
    refresh_token: REFRESH_TOKEN,
  });
});

test('refreshLogin: it asks Google at the given token address (Google\'s by default)', async () => {
  const fetch = fakeFetch(goodAnswer);
  await auth.refreshLogin({ config, refreshToken: REFRESH_TOKEN, fetch, now: () => NOW });
  assert.equal(fetch.calls[0].url, auth.GOOGLE.tokenUrl);
});

test('refreshLogin: the nonce of the token is not asked for', async () => {
  const fetch = fakeFetch(() => answer(200, { id_token: idToken({ ...baseClaims(), nonce: 'any' }) }));
  assert.deepEqual(await refresh(fetch), { email: 'a@example.com', verifiedAt: NOW });
});

test('refreshLogin: a 4xx answer (the saved sign-in is refused) is "rejected"', async () => {
  await rejectsAuth(refresh(fakeFetch(() => answer(400, { error: 'invalid_grant' }))), 'rejected', HIDDEN);
  await rejectsAuth(refresh(fakeFetch(() => answer(401, { error: 'invalid_client' }))), 'rejected', HIDDEN);
});

test('refreshLogin: a 408 or 429 answer (try again later) is "network", any other 4xx is "rejected"', async () => {
  for (const status of [408, 429]) await rejectsAuth(refresh(fakeFetch(() => answer(status, {}))), 'network', HIDDEN);
  for (const status of [400, 401, 403, 404]) await rejectsAuth(refresh(fakeFetch(() => answer(status, {}))), 'rejected', HIDDEN);
});

test('refreshLogin: a fetch that throws or a 5xx answer is "network"', async () => {
  const offline = fakeFetch(() => {
    throw new Error(`connect ECONNREFUSED (${SECRET})`);
  });
  await rejectsAuth(refresh(offline), 'network', HIDDEN);
  await rejectsAuth(refresh(fakeFetch(() => answer(503, {}))), 'network', HIDDEN);
  await rejectsAuth(refresh(fakeFetch(() => answer(500, {}))), 'network', HIDDEN);
});

test('refreshLogin: an ID token of another domain is "domain", of another client "claims", without the email in the message', async () => {
  const other = fakeFetch(() => answer(200, { id_token: idToken({ ...baseClaims(), hd: 'other.com', email: 'a@other.com' }) }));
  await rejectsAuth(refresh(other), 'domain', HIDDEN);
  const stranger = fakeFetch(() => answer(200, { id_token: idToken({ ...baseClaims(), aud: 'other-client' }) }));
  await rejectsAuth(refresh(stranger), 'claims', HIDDEN);
});

test('refreshLogin: a 2xx answer that is not JSON, not an object or without an id_token is "claims"', async () => {
  const bodies = [new Response('<html>', { status: 200 }), answer(200, null), answer(200, []), answer(200, {}), answer(200, { id_token: 5 })];
  for (const body of bodies) await rejectsAuth(refresh(fakeFetch(() => body)), 'claims', HIDDEN);
});

test('refreshLogin: the request gets a signal that times out after REQUEST_TIMEOUT_MS unless requestTimeoutMs says otherwise', async () => {
  const asked = [];
  const original = AbortSignal.timeout;
  AbortSignal.timeout = (ms) => {
    asked.push(ms);
    return original.call(AbortSignal, ms);
  };
  try {
    const fetch = fakeFetch(goodAnswer);
    await refresh(fetch);
    await refresh(fakeFetch(goodAnswer), { requestTimeoutMs: 20 });
    assert.deepEqual(asked, [auth.REQUEST_TIMEOUT_MS, 20]);
    assert.ok(fetch.calls[0].init.signal instanceof AbortSignal);
    assert.equal(fetch.calls[0].init.signal.aborted, false);
  } finally {
    AbortSignal.timeout = original;
  }
});

test('refreshLogin: a request that hangs is aborted after requestTimeoutMs and is "network"', async () => {
  const fetch = hangingFetch();
  await within(1000, rejectsAuth(refresh(fetch, { requestTimeoutMs: 20 }), 'network', HIDDEN));
  assert.equal(fetch.signals.length, 1);
  assert.equal(fetch.signals[0].aborted, true);
});

test('refreshLogin: a clock that gives no number, a fetch that is no function or a timeout that is no number is the caller\'s bug (a TypeError), not a sign-in outcome', async () => {
  const callerBug = (err) => err instanceof TypeError && !(err instanceof auth.AuthError);
  await assert.rejects(refresh(fakeFetch(goodAnswer), { now: () => NaN }), callerBug);
  await assert.rejects(refresh(undefined), callerBug);
  await assert.rejects(refresh(fakeFetch(goodAnswer), { endpoints: null }), callerBug);
  await assert.rejects(refresh(fakeFetch(goodAnswer), { requestTimeoutMs: 'soon' }), callerBug);
});

/** Runs `body(google)` against a fake Google on 127.0.0.1 and closes it afterwards. */
async function withGoogle(body, options = {}) {
  const google = await startFakeGoogle({ clientId: CLIENT_ID, clientSecret: SECRET, ...options });
  try {
    await body(google);
  } finally {
    await google.close();
  }
}

/**
 * Starts loginWithBrowser against `google`. `url` gives the login address the app opened (as a URL), `opens` all the
 * addresses it opened, `result` the outcome.
 */
function startLogin(google, options = {}) {
  const opens = [];
  let opened;
  const url = new Promise((resolve) => {
    opened = resolve;
  });
  const result = auth.loginWithBrowser({
    config,
    fetch,
    now: () => NOW,
    endpoints: google.endpoints,
    timeoutMs: 10000, // (a test that fails before the login ends does not keep the process waiting for the default 5 minutes)
    openBrowser: (address) => {
      opens.push(address);
      opened(new URL(address));
    },
    ...options,
  });
  result.catch(() => {}); // the test reads the outcome later: a rejection in between is not an unhandled one
  // A login that ends without opening the browser fails the test instead of hanging it.
  const ended = result.then(() => {
    throw new Error('the login ended without opening the browser');
  });
  return { result, opens, url: Promise.race([url, ended]) };
}

const redirectUriOf = (url) => new URL(url.searchParams.get('redirect_uri'));
const goodCallback = (url) => ({ code: 'c1', state: url.searchParams.get('state') });

/** The browser reads Google's sign-in page: the fake Google takes note of the login address. */
async function visit(url) {
  await (await fetch(url)).text();
}

/** The browser comes back to the app: GET of the redirect address (or of `pathname` on the same port) with `params`. */
function callback(url, params, pathname) {
  return fetch(callbackAddress(url, params, pathname));
}

/** The address of the browser's callback: the redirect address (or `pathname` on the same port) with `params`. */
function callbackAddress(url, params, pathname) {
  const back = redirectUriOf(url);
  if (pathname !== undefined) back.pathname = pathname;
  for (const [name, value] of Object.entries(params)) back.searchParams.set(name, value);
  return back;
}

/** Plays the browser through a whole login with a good callback. Gives the login address and what the browser got. */
async function finishLogin(login) {
  const url = await login.url;
  await visit(url);
  const back = await callback(url, goodCallback(url));
  return { url, status: back.status, text: await back.text() };
}

/** Connects to `port` (on `host`): gives the error code when nothing listens, fails when the connection is made. */
function refuses(port, host = '127.0.0.1') {
  return new Promise((resolve, reject) => {
    const socket = net.connect(Number(port), host);
    socket.once('connect', () => {
      socket.destroy();
      reject(new Error(`port ${port} is still open`));
    });
    socket.once('error', (err) => resolve(err.code));
  });
}

test('loginWithBrowser: the browser comes back with the code, the app swaps it for the tokens and closes its port', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google);
    const url = await login.url;
    const redirect = redirectUriOf(url);
    assert.equal(redirect.hostname, '127.0.0.1');
    assert.equal(redirect.pathname, '/oauth2/callback');
    assert.equal(url.searchParams.get('client_id'), CLIENT_ID);

    await visit(url);
    const back = await callback(url, goodCallback(url));
    assert.equal(back.status, 200);
    assert.match(back.headers.get('content-type'), /^text\/html; charset=utf-8$/i);
    assert.match(await back.text(), /로그인되었습니다/);

    assert.deepEqual(await login.result, { refreshToken: 'rt-1', email: 'a@example.com', verifiedAt: NOW });
    assert.equal(await refuses(redirect.port), 'ECONNREFUSED');
    assert.equal(login.opens.length, 1);

    assert.equal(google.requests.length, 1);
    const { code_verifier: verifier, ...rest } = google.requests[0];
    assert.deepEqual(rest, {
      grant_type: 'authorization_code',
      code: 'c1',
      client_id: CLIENT_ID,
      client_secret: SECRET,
      redirect_uri: redirect.href,
    });
    assert.equal(crypto.createHash('sha256').update(verifier).digest('base64url'), url.searchParams.get('code_challenge'));
  });
});

test('loginWithBrowser: a callback with a wrong or missing state gets 400 and the app keeps waiting for the right one', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google);
    const url = await login.url;
    await visit(url);
    for (const params of [{ code: 'c1', state: 'not-the-state' }, { code: 'c1' }, { error: 'access_denied', state: 'not-the-state' }]) {
      const wrong = await callback(url, params);
      assert.equal(wrong.status, 400, JSON.stringify(params));
      await wrong.text();
    }
    assert.equal(google.requests.length, 0);

    const back = await callback(url, goodCallback(url));
    assert.equal(back.status, 200);
    await back.text();
    assert.equal((await login.result).refreshToken, 'rt-1');
    assert.equal(google.requests.length, 1);
  });
});

test('loginWithBrowser: only /oauth2/callback is served, other paths get 404 and the app keeps waiting', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google);
    const url = await login.url;
    await visit(url);
    for (const pathname of ['/', '/favicon.ico', '/oauth2/callback/more', '/oauth2']) {
      const other = await callback(url, goodCallback(url), pathname);
      assert.equal(other.status, 404, pathname);
      await other.text();
    }
    assert.equal(google.requests.length, 0);

    const back = await callback(url, goodCallback(url));
    assert.equal(back.status, 200);
    await back.text();
    assert.equal((await login.result).email, 'a@example.com');
  });
});

test('loginWithBrowser: a callback with an error is "denied", the port is closed and the error text is not echoed', async () => {
  await withGoogle(async (google) => {
    for (const error of ['access_denied', '<script>alert(1)</script>']) {
      const login = startLogin(google);
      const url = await login.url;
      const back = await callback(url, { error, state: url.searchParams.get('state') });
      assert.notEqual(back.status, 200);
      assert.ok(!(await back.text()).includes(error));
      await rejectsAuth(login.result, 'denied', HIDDEN);
      assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
    }
    assert.equal(google.requests.length, 0);
  });
});

test('loginWithBrowser: no callback in timeoutMs is "timeout" and the port is closed', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google, { timeoutMs: 50 });
    const url = await login.url;
    await rejectsAuth(login.result, 'timeout', HIDDEN);
    assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
  });
});

const LOGIN_FAILURES = [
  { name: 'a token answer without a refresh_token', code: 'claims', tokens: ({ body }) => ({ status: 200, body: { id_token: body.id_token } }) },
  { name: 'a token answer without an id_token', code: 'claims', tokens: () => ({ status: 200, body: { refresh_token: 'rt-1' } }) },
  { name: 'an account of another domain', code: 'domain', claims: { hd: 'other.com', email: 'a@other.com' } },
  { name: 'an ID token for another nonce', code: 'claims', claims: { nonce: 'asked-by-someone-else' } },
  { name: 'a 400 from the token endpoint', code: 'rejected', tokens: () => ({ status: 400, body: { error: 'invalid_grant' } }) },
  { name: 'a 503 from the token endpoint', code: 'network', tokens: () => ({ status: 503, body: {} }) },
  { name: 'a 429 from the token endpoint', code: 'network', tokens: () => ({ status: 429, body: {} }) },
  { name: 'a 408 from the token endpoint', code: 'network', tokens: () => ({ status: 408, body: {} }) },
  { name: 'a 401 from the token endpoint', code: 'rejected', tokens: () => ({ status: 401, body: { error: 'invalid_client' } }) },
];

for (const { name, code, claims, tokens } of LOGIN_FAILURES) {
  test(`loginWithBrowser: ${name} is "${code}", the browser is told it did not work and the port is closed`, async () => {
    await withGoogle(async (google) => {
      if (tokens) google.setTokenResponse(tokens);
      const login = startLogin(google);
      const browser = await finishLogin(login);
      assert.equal(browser.status, 400);
      assert.ok(!browser.text.includes('로그인되었습니다'));
      assert.ok(!browser.text.includes(SECRET));
      await rejectsAuth(login.result, code, HIDDEN);
      assert.equal(await refuses(redirectUriOf(browser.url).port), 'ECONNREFUSED');
    }, { claims });
  });
}

test('loginWithBrowser: a fetch that throws is "network"', async () => {
  await withGoogle(async (google) => {
    const offline = async () => {
      throw new Error('offline');
    };
    const login = startLogin(google, { fetch: offline });
    const browser = await finishLogin(login);
    assert.equal(browser.status, 400);
    await rejectsAuth(login.result, 'network', HIDDEN);
    assert.equal(await refuses(redirectUriOf(browser.url).port), 'ECONNREFUSED');
  });
});

test('loginWithBrowser: a token request that hangs is aborted when the login times out: "timeout", port closed', async () => {
  const fetch = hangingFetch();
  const login = startLogin({ endpoints: ENDPOINTS }, { fetch, timeoutMs: 100 });
  const url = await login.url;
  callback(url, goodCallback(url)).catch(() => {}); // the app drops this connection when the login ends
  await within(3000, rejectsAuth(login.result, 'timeout', HIDDEN));
  assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
  assert.equal(fetch.signals.length, 1);
  assert.equal(fetch.signals[0].aborted, true);
});

test('loginWithBrowser: a clock that gives no number is the caller\'s bug (a TypeError), not a sign-in outcome', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google, { now: () => NaN });
    await finishLogin(login);
    await assert.rejects(login.result, (err) => err instanceof TypeError && !(err instanceof auth.AuthError));
  });
});

test('loginWithBrowser: an openBrowser that throws or rejects ends the login with that error and closes the port', async () => {
  const boom = new Error('no browser');
  const failures = [
    () => {
      throw boom;
    },
    async () => {
      throw boom;
    },
  ];
  for (const fail of failures) {
    let url;
    const login = auth.loginWithBrowser({
      config,
      fetch,
      now: () => NOW,
      endpoints: ENDPOINTS,
      openBrowser: (address) => {
        url = new URL(address);
        return fail();
      },
    });
    await assert.rejects(login, (err) => err === boom);
    assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
  }
});

test('loginWithBrowser: the port is open on 127.0.0.1 only, not on ::1 or another address of this computer', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google);
    const url = await login.url;
    const elsewhere = Object.values(os.networkInterfaces()).flat().filter((one) => one.family === 'IPv4' && !one.internal);
    for (const host of ['::1', ...elsewhere.map((one) => one.address)]) await refuses(redirectUriOf(url).port, host);
    await visit(url);
    const back = await callback(url, goodCallback(url));
    assert.equal(back.status, 200);
    await back.text();
    await login.result;
  });
});

test('loginWithBrowser: the state is good for one callback, a second one while the code is being swapped gets 400', async () => {
  await withGoogle(async (google) => {
    let release;
    const gate = new Promise((resolve) => {
      release = resolve;
    });
    let reached;
    const atGoogle = new Promise((resolve) => {
      reached = resolve;
    });
    const calls = [];
    const slowFetch = async (...args) => {
      calls.push(args);
      reached();
      await gate;
      return fetch(...args);
    };
    const login = startLogin(google, { fetch: slowFetch });
    try {
      const url = await login.url;
      await visit(url);
      const first = callback(url, goodCallback(url)); // answered only when the swap is done
      first.catch(() => {});
      await atGoogle;
      const second = await callback(url, goodCallback(url));
      assert.equal(second.status, 400);
      await second.text();
      release();
      const back = await first;
      assert.equal(back.status, 200);
      await back.text();
      assert.equal((await login.result).refreshToken, 'rt-1');
      assert.equal(calls.length, 1);
    } finally {
      release();
    }
  });
});

test('loginWithBrowser: a connection left open by a stalled browser does not keep the login from ending', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google);
    const url = await login.url;
    const stalled = net.connect(Number(redirectUriOf(url).port), '127.0.0.1');
    stalled.on('error', () => {}); // (the app closes it)
    try {
      await once(stalled, 'connect');
      stalled.write('GET /oauth2/callback HTTP/1.1\r\nHost: 127.0.0.1\r\n'); // a request that never ends
      await visit(url);
      const back = await callback(url, goodCallback(url));
      await back.text();
      assert.equal((await within(3000, login.result)).refreshToken, 'rt-1');
      await once(stalled, 'close');
    } finally {
      stalled.destroy();
    }
  });
});

/** A browser that sends the callback with a raw request. Gives the socket once the request is out, so the test can close it. */
async function sendCallback(url, params) {
  const back = callbackAddress(url, params);
  const socket = net.connect(Number(back.port), '127.0.0.1');
  socket.on('error', () => {}); // (a closed connection is what the tests are about)
  const request = `GET ${back.pathname}${back.search} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n`;
  await new Promise((resolve) => socket.write(request, resolve));
  return socket;
}

/** A `fetch` that waits for `release()` before it goes on to Google. `atGoogle` resolves once it has been called (the app swaps the code). */
function gatedFetch() {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  let reached;
  const atGoogle = new Promise((resolve) => {
    reached = resolve;
  });
  const gated = async (...args) => {
    reached();
    await gate;
    return fetch(...args);
  };
  return { fetch: gated, atGoogle, release };
}

/**
 * The browser sends the good callback and the tab closes (the connection is destroyed) while the app swaps the code. Gives the
 * login address; the swap goes on after the connection is gone.
 */
async function leaveDuringSwap(login, swap) {
  const url = await login.url;
  await visit(url);
  const socket = await sendCallback(url, goodCallback(url));
  try {
    await swap.atGoogle;
    socket.destroy();
    await once(socket, 'close');
    // A round trip through the app: the closed connection was seen by the app before this answer comes.
    await (await callback(url, { state: 'barrier' })).text();
  } finally {
    socket.destroy();
    swap.release();
  }
  return url;
}

test('loginWithBrowser: a browser that closes the connection during the swap does not stop the login from succeeding', async () => {
  await withGoogle(async (google) => {
    const swap = gatedFetch();
    const login = startLogin(google, { fetch: swap.fetch, timeoutMs: 10000 });
    const url = await leaveDuringSwap(login, swap);
    assert.deepEqual(await within(2000, login.result), { refreshToken: 'rt-1', email: 'a@example.com', verifiedAt: NOW });
    assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
    assert.equal(google.requests.length, 1);
  });
});

test('loginWithBrowser: a browser that closes the connection during a swap that fails gets the real error, not "timeout"', async () => {
  await withGoogle(async (google) => {
    google.setTokenResponse(() => ({ status: 400, body: { error: 'invalid_grant' } }));
    const swap = gatedFetch();
    const login = startLogin(google, { fetch: swap.fetch, timeoutMs: 10000 });
    const url = await leaveDuringSwap(login, swap);
    await within(2000, rejectsAuth(login.result, 'rejected', HIDDEN));
    assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
  });
});

test('loginWithBrowser: a browser that sends the error callback and is gone is "denied" at once', async () => {
  await withGoogle(async (google) => {
    const login = startLogin(google, { timeoutMs: 10000 });
    const url = await login.url;
    const socket = await sendCallback(url, { error: 'access_denied', state: url.searchParams.get('state') });
    socket.destroy();
    await within(2000, rejectsAuth(login.result, 'denied', HIDDEN));
    assert.equal(await refuses(redirectUriOf(url).port), 'ECONNREFUSED');
    assert.equal(google.requests.length, 0);
  });
});

// --- The saved sign-in: the encrypted file (createStore) and the check when the app starts (startupCheck) ---

const flip = (bytes) => Buffer.from(Uint8Array.from(bytes, (byte) => byte ^ 0xff));

/**
 * A stand-in for Electron's safeStorage. Its "encryption" flips every byte under a fixed header, so the saved text is not
 * readable in the file. `decryptString` throws on bytes that did not come from `encryptString`, as Electron's does.
 */
function fakeSafeStorage(available = true) {
  const header = Buffer.from('enc:');
  return {
    isEncryptionAvailable: () => available,
    encryptString: (text) => Buffer.concat([header, flip(Buffer.from(text, 'utf8'))]),
    decryptString: (bytes) => {
      if (!bytes.subarray(0, header.length).equals(header)) {
        throw new Error('Error while decrypting the ciphertext provided to safeStorage.decryptString.');
      }
      return flip(bytes.subarray(header.length)).toString('utf8');
    },
  };
}

const STORED = { refreshToken: REFRESH_TOKEN, email: 'old@example.com', lastVerifiedAt: NOW - 1000 };

/** A store whose file is in a folder that does not exist yet (inside a temp folder that goes away after the test). */
function tempStore(t, safeStorage = fakeSafeStorage()) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'avatar-store-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const file = path.join(dir, 'login', 'login.bin');
  return { file, safeStorage, store: auth.createStore({ file, safeStorage }) };
}

test('createStore: what is saved comes back from load; the file holds only the encrypted text and is private to the user', (t) => {
  const { file, safeStorage, store } = tempStore(t);
  assert.equal(store.canPersist, true);
  assert.equal(store.load(), null);
  store.save(STORED);
  assert.deepEqual(store.load(), STORED);
  const bytes = fs.readFileSync(file);
  for (const secret of [REFRESH_TOKEN, 'old@example.com']) assert.ok(!bytes.includes(secret), `the file holds "${secret}"`);
  assert.deepEqual(JSON.parse(safeStorage.decryptString(bytes)), STORED);
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
});

test('createStore: save keeps exactly the three fields and replaces the file by a rename, leaving no temp file', (t) => {
  const { file, safeStorage, store } = tempStore(t);
  store.save(STORED);
  const inode = fs.statSync(file).ino;
  const next = { refreshToken: 'rt-2', email: 'b@example.com', lastVerifiedAt: NOW, accessToken: 'at-1', extra: 'x' };
  store.save(next);
  const only = { refreshToken: 'rt-2', email: 'b@example.com', lastVerifiedAt: NOW };
  assert.deepEqual(store.load(), only);
  assert.deepEqual(JSON.parse(safeStorage.decryptString(fs.readFileSync(file))), only);
  assert.notEqual(fs.statSync(file).ino, inode, 'the new content was written to a new file and renamed over the old one');
  assert.deepEqual(fs.readdirSync(path.dirname(file)), ['login.bin']);
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
});

test('createStore: a save is private to the user (0600) even over files that were there with other permissions', (t) => {
  const { file, store } = tempStore(t);
  fs.mkdirSync(path.dirname(file));
  // An earlier file of the store and a temp file an older version left behind, both open to everyone.
  fs.writeFileSync(file, 'old');
  fs.writeFileSync(`${file}.tmp`, 'old');
  fs.chmodSync(file, 0o644);
  fs.chmodSync(`${file}.tmp`, 0o644);
  store.save(STORED);
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
  assert.deepEqual(store.load(), STORED);
  assert.equal(fs.readFileSync(`${file}.tmp`, 'utf8'), 'old'); // (a file the store does not know is left alone)
  assert.equal(fs.statSync(`${file}.tmp`).mode & 0o777, 0o644);
});

test('createStore: a save that fails (the rename cannot replace a folder) is thrown and leaves no temp file', (t) => {
  const { file, store } = tempStore(t);
  fs.mkdirSync(file, { recursive: true }); // a folder where the file should be
  assert.throws(() => store.save(STORED), (err) => err instanceof Error && !(err instanceof TypeError));
  assert.deepEqual(fs.readdirSync(path.dirname(file)), ['login.bin']);
  assert.deepEqual(fs.readdirSync(file), []);
});

test('createStore: a save that fails (the folder cannot be written to) is thrown and leaves no temp file', {
  skip: process.getuid?.() === 0 && 'root can write to a read-only folder',
}, (t) => {
  const { file, store } = tempStore(t);
  const dir = path.dirname(file);
  fs.mkdirSync(dir);
  fs.chmodSync(dir, 0o500);
  try {
    assert.throws(() => store.save(STORED), (err) => err instanceof Error && !(err instanceof TypeError));
    assert.deepEqual(fs.readdirSync(dir), []);
  } finally {
    fs.chmodSync(dir, 0o700);
  }
});

test('createStore: a save of something that is not a saved sign-in is the caller\'s bug (a TypeError) and writes nothing', (t) => {
  const { file, store } = tempStore(t);
  const bad = [
    undefined,
    null,
    {},
    { ...STORED, refreshToken: '' },
    { ...STORED, email: 5 },
    { ...STORED, lastVerifiedAt: NaN },
    { refreshToken: REFRESH_TOKEN, email: 'a@example.com', verifiedAt: NOW }, // (the login's `verifiedAt`, not `lastVerifiedAt`)
  ];
  for (const state of bad) assert.throws(() => store.save(state), TypeError);
  assert.equal(fs.existsSync(path.dirname(file)), false);
});

test('createStore: load gives null and never throws for a missing, unreadable, undecryptable, not JSON or wrongly shaped file', (t) => {
  const { file, safeStorage, store } = tempStore(t);
  assert.equal(store.load(), null); // (no file, no folder)
  fs.mkdirSync(path.dirname(file));
  const expectNull = (what) => assert.equal(store.load(), null, what);

  fs.writeFileSync(file, 'not encrypted at all');
  expectNull('bytes that do not decrypt');
  fs.writeFileSync(file, safeStorage.encryptString('{"refreshToken": '));
  expectNull('text that is not JSON');
  const shapes = [null, 5, 'text', [], [STORED], {}];
  for (const name of Object.keys(STORED)) shapes.push({ ...STORED, [name]: undefined }); // (a key left out)
  shapes.push(
    { ...STORED, refreshToken: '' },
    { ...STORED, refreshToken: 7 },
    { ...STORED, email: null },
    { ...STORED, lastVerifiedAt: '1000' },
    { ...STORED, lastVerifiedAt: null },
  );
  for (const shape of shapes) {
    fs.writeFileSync(file, safeStorage.encryptString(JSON.stringify(shape)));
    expectNull(`the shape ${JSON.stringify(shape)}`);
  }
  fs.rmSync(file);
  fs.mkdirSync(file);
  expectNull('a folder where the file should be');

  fs.rmSync(file, { recursive: true });
  fs.writeFileSync(file, safeStorage.encryptString(JSON.stringify({ ...STORED, extra: 'x' })));
  assert.deepEqual(store.load(), STORED, 'a field of another kind is not given back');
});

test('createStore: clear removes the file, and is no error when there is none', (t) => {
  const { file, store } = tempStore(t);
  store.clear(); // (no file, no folder)
  store.save(STORED);
  assert.ok(fs.existsSync(file));
  store.clear();
  assert.equal(fs.existsSync(file), false);
  assert.equal(store.load(), null);
  store.clear();
});

test('createStore: without a system that encrypts, canPersist is false, save writes nothing and load gives null', (t) => {
  const { file, store } = tempStore(t, fakeSafeStorage(false));
  assert.equal(store.canPersist, false);
  store.save(STORED);
  assert.equal(fs.existsSync(path.dirname(file)), false);
  assert.equal(store.load(), null);

  // A file from a time when encryption worked is not read, but clear still removes it.
  const writer = auth.createStore({ file, safeStorage: fakeSafeStorage(true) });
  writer.save(STORED);
  assert.deepEqual(writer.load(), STORED);
  assert.equal(store.load(), null);
  store.clear();
  assert.equal(fs.existsSync(file), false);
});

test('createStore: canPersist is asked once, when the store is created', (t) => {
  let asked = 0;
  const safeStorage = { ...fakeSafeStorage(true), isEncryptionAvailable: () => ++asked > 0 };
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'avatar-store-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const store = auth.createStore({ file: path.join(dir, 'login.bin'), safeStorage });
  assert.equal(asked, 1);
  store.save(STORED);
  store.load();
  assert.equal(store.canPersist, true);
  assert.equal(asked, 1);
});

/** A store that keeps one saved sign-in in memory and notes what the app did with it. */
function fakeStore(saved) {
  const store = {
    canPersist: true,
    saved,
    saves: [],
    clears: 0,
    load: () => store.saved,
    save: (state) => {
      store.saves.push(state);
      store.saved = state;
    },
    clear: () => {
      store.clears += 1;
      store.saved = null;
    },
  };
  return store;
}

/** startupCheck with the fake clock and the fake endpoints, changed by `options`. */
function startup(store, fetch, options = {}) {
  return auth.startupCheck({ config, store, fetch, now: () => NOW, endpoints: ENDPOINTS, ...options });
}

const unreachable = () => {
  throw new Error('connect ECONNREFUSED');
};

test('startupCheck: with nothing saved the person has to sign in, and Google is not asked', async () => {
  const store = fakeStore(null);
  const fetch = fakeFetch(goodAnswer);
  assert.deepEqual(await startup(store, fetch), { state: 'login', reason: 'none' });
  assert.equal(fetch.calls.length, 0);
  assert.deepEqual(store.saves, []);
});

test('startupCheck: a saved sign-in that Google confirms opens the app and is saved again with the time of the check', async () => {
  const store = fakeStore(STORED);
  const fetch = fakeFetch(goodAnswer);
  assert.deepEqual(await startup(store, fetch, { now: () => NOW + 5 }), { state: 'ok', email: 'a@example.com' });
  assert.deepEqual(store.saves, [{ refreshToken: REFRESH_TOKEN, email: 'a@example.com', lastVerifiedAt: NOW + 5 }]);
  assert.equal(store.clears, 0);
  assert.equal(fetch.calls.length, 1);
  assert.equal(fetch.calls[0].url, ENDPOINTS.tokenUrl);
  const form = Object.fromEntries(new URLSearchParams(fetch.calls[0].init.body));
  assert.equal(form.grant_type, 'refresh_token');
  assert.equal(form.refresh_token, REFRESH_TOKEN);
});

test('startupCheck: it asks Google at the token address of GOOGLE by default', async () => {
  const fetch = fakeFetch(goodAnswer);
  await auth.startupCheck({ config, store: fakeStore(STORED), fetch, now: () => NOW });
  assert.equal(fetch.calls[0].url, auth.GOOGLE.tokenUrl);
});

const STARTUP_REFUSALS = [
  { name: 'Google refusing the saved sign-in (invalid_grant)', reason: 'rejected', fetch: () => answer(400, { error: 'invalid_grant' }) },
  {
    name: 'an account that is not in a company domain',
    reason: 'domain',
    fetch: () => answer(200, { id_token: idToken({ ...baseClaims(), hd: 'other.com', email: 'a@other.com' }) }),
  },
  {
    name: 'an ID token for another client',
    reason: 'claims',
    fetch: () => answer(200, { id_token: idToken({ ...baseClaims(), aud: 'other-client' }) }),
  },
];

for (const { name, reason, fetch } of STARTUP_REFUSALS) {
  test(`startupCheck: ${name} erases the saved sign-in and asks for a new one ("${reason}")`, async () => {
    const store = fakeStore(STORED);
    assert.deepEqual(await startup(store, fakeFetch(fetch)), { state: 'login', reason });
    assert.equal(store.clears, 1);
    assert.equal(store.saved, null);
    assert.deepEqual(store.saves, []);
  });
}

const NETWORK_FAILURES = [
  ['a fetch that throws', () => fakeFetch(unreachable)],
  ['a 503 answer', () => fakeFetch(() => answer(503, {}))],
  ['a 429 answer', () => fakeFetch(() => answer(429, {}))],
  ['a 408 answer', () => fakeFetch(() => answer(408, {}))],
];

test('startupCheck: when Google cannot be reached, the saved sign-in opens the app inside the offline grace, without a new save', async () => {
  for (const [name, makeFetch] of NETWORK_FAILURES) {
    const store = fakeStore(STORED);
    const now = () => STORED.lastVerifiedAt + 60 * 60 * 1000;
    assert.deepEqual(await startup(store, makeFetch(), { now }), { state: 'ok', email: 'old@example.com' }, name);
    assert.deepEqual(store.saves, [], name);
    assert.equal(store.clears, 0, name);
    assert.equal(store.saved, STORED, name);
  }
});

test('startupCheck: the offline grace is 0 to OFFLINE_GRACE_MS after the last check; a later time or a clock set back is offline', async () => {
  const ages = [
    [-1, { state: 'offline' }],
    [0, { state: 'ok', email: 'old@example.com' }],
    [auth.OFFLINE_GRACE_MS, { state: 'ok', email: 'old@example.com' }],
    [auth.OFFLINE_GRACE_MS + 1, { state: 'offline' }],
    [10 * auth.OFFLINE_GRACE_MS, { state: 'offline' }],
  ];
  for (const [age, expected] of ages) {
    const store = fakeStore(STORED);
    const now = () => STORED.lastVerifiedAt + age;
    assert.deepEqual(await startup(store, fakeFetch(unreachable), { now }), expected, `${age} ms after the last check`);
    assert.equal(store.clears, 0, `${age} ms`); // (offline is not a reason to forget the sign-in)
    assert.deepEqual(store.saves, [], `${age} ms`);
    assert.equal(store.saved, STORED, `${age} ms`);
  }
});

test('startupCheck: a caller bug (a clock that gives no number, a fetch that is no function) is a TypeError, not a sign-in outcome, and nothing is erased or saved', async () => {
  const callerBug = (err) => err instanceof TypeError && !(err instanceof auth.AuthError);
  const runs = [
    (store) => startup(store, fakeFetch(goodAnswer), { now: () => NaN }),
    (store) => startup(store, fakeFetch(goodAnswer), { now: undefined }),
    (store) => startup(store, undefined),
    (store) => startup(store, fakeFetch(unreachable), { now: () => NaN }),
    (store) => startup(store, fakeFetch(unreachable), { now: undefined }),
  ];
  for (const run of runs) {
    const store = fakeStore(STORED);
    await assert.rejects(run(store), callerBug);
    assert.equal(store.clears, 0);
    assert.deepEqual(store.saves, []);
  }
});

test('startupCheck: an error that is not an AuthError is thrown as it is, and nothing is erased or saved', async () => {
  const boom = new Error('boom');
  const broken = fakeFetch(() => ({
    get status() {
      throw boom;
    },
  }));
  const store = fakeStore(STORED);
  await assert.rejects(startup(store, broken), (err) => err === boom);
  assert.equal(store.clears, 0);
  assert.deepEqual(store.saves, []);
});

test('startupCheck: the log gets one result code per start, and nothing of the tokens or the emails', async () => {
  const stored = { refreshToken: 'rt-secret-9', email: 'stored.person@example.com', lastVerifiedAt: NOW - 1000 };
  const token = (claims) => answer(200, { id_token: idToken({ ...baseClaims(), email: 'fresh.person@example.com', ...claims }) });
  // (what a failing fetch says may hold the secrets: none of it is logged)
  const leaky = () => {
    throw new Error('offline stored.person@example.com rt-secret-9');
  };
  const pastGrace = { now: () => stored.lastVerifiedAt + auth.OFFLINE_GRACE_MS + 1 };
  const runs = [
    ['startup: none', null, () => token()],
    ['startup: ok', stored, () => token()],
    ['startup: rejected', stored, () => answer(400, { error: 'invalid_grant' })],
    ['startup: domain', stored, () => token({ hd: 'other.com', email: 'fresh.person@other.com' })],
    ['startup: claims', stored, () => token({ aud: 'other-client' })],
    ['startup: grace', stored, leaky],
    ['startup: offline', stored, leaky, pastGrace],
  ];
  for (const [line, saved, answerOf, options] of runs) {
    const lines = [];
    await startup(fakeStore(saved), fakeFetch(answerOf), { log: (text) => lines.push(text), ...options });
    assert.deepEqual(lines, [line]);
    for (const secret of ['rt-secret', 'stored.person', 'fresh.person', 'example.com', 'other.com']) {
      assert.ok(!lines.join('\n').includes(secret), `the log holds "${secret}": ${lines}`);
    }
  }
});

test('startupCheck: a save that fails after Google confirmed the sign-in does not stop the start, and the log says only that', async () => {
  const store = fakeStore(STORED);
  store.save = () => {
    throw new Error("ENOSPC: disk full, write '/Users/someone/Library/Application Support/login.bin.tmp'");
  };
  const lines = [];
  const result = await startup(store, fakeFetch(goodAnswer), { log: (text) => lines.push(text) });
  assert.deepEqual(result, { state: 'ok', email: 'a@example.com' });
  assert.deepEqual(lines, ['startup: save failed']);
  for (const hidden of ['disk full', 'ENOSPC', '/Users/', 'login.bin', REFRESH_TOKEN, 'a@example.com', 'old@example.com']) {
    assert.ok(!lines.join('\n').includes(hidden), `the log holds "${hidden}": ${lines}`);
  }
  assert.equal(store.clears, 0);
});

test('startupCheck: a TypeError from save (a state of the wrong shape) is the caller\'s bug and is thrown as it is', async () => {
  const bug = new TypeError('the store saves another shape');
  const store = fakeStore(STORED);
  store.save = () => {
    throw bug;
  };
  const lines = [];
  await assert.rejects(startup(store, fakeFetch(goodAnswer), { log: (text) => lines.push(text) }), (err) => err === bug);
  assert.equal(store.clears, 0);
  assert.ok(!lines.includes('startup: ok'), `the start is not logged as ok: ${lines}`);
});

test('startupCheck with the real store: a confirmed sign-in is saved again, a refused one is erased from the file', async (t) => {
  const { file, store } = tempStore(t);
  store.save(STORED);
  assert.deepEqual(await startup(store, fakeFetch(goodAnswer)), { state: 'ok', email: 'a@example.com' });
  assert.deepEqual(store.load(), { refreshToken: REFRESH_TOKEN, email: 'a@example.com', lastVerifiedAt: NOW });
  assert.deepEqual(
    await startup(store, fakeFetch(() => answer(400, { error: 'invalid_grant' }))),
    { state: 'login', reason: 'rejected' },
  );
  assert.equal(fs.existsSync(file), false);
  assert.deepEqual(await startup(store, fakeFetch(goodAnswer)), { state: 'login', reason: 'none' });
});

test('startupCheck with a store that cannot persist: the person signs in at every start', async (t) => {
  const { store } = tempStore(t, fakeSafeStorage(false));
  store.save(STORED);
  const fetch = fakeFetch(goodAnswer);
  assert.deepEqual(await startup(store, fetch), { state: 'login', reason: 'none' });
  assert.equal(fetch.calls.length, 0);
});
