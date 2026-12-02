'use strict';
// Test helpers. Not a test: the name does not match test/*.test.js, so `npm test` does not run it.
const crypto = require('node:crypto');
const http = require('node:http');

/** An unsigned ID token ("a.<payload>.c"): the payload is `claims` as base64url JSON, like the token endpoint's (without the signature). */
function idToken(claims) {
  const payload = Buffer.from(JSON.stringify(claims)).toString('base64url');
  return `a.${payload}.c`;
}

/** The whole body of a request, as text. */
function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    req.on('error', reject);
  });
}

/**
 * A fake Google on 127.0.0.1: the token endpoint (`endpoints.tokenUrl`) and a sign-in page (`endpoints.authUrl`) that only
 * takes note of the login address the browser opens (its `code_challenge`, `nonce` and `redirect_uri`), which is how the
 * token endpoint can check a login request against it.
 *
 * A login request (`grant_type=authorization_code`) has to be a form POST whose `code_verifier` hashes (SHA-256) to the
 * noted `code_challenge` and whose `client_id`, `client_secret` and `redirect_uri` are the right ones. It then gets
 * `{ id_token, refresh_token: "rt-1" }`: the ID token has the `nonce` of the noted login address, and `claims` change its
 * other claims (the base ones are a verified `a@example.com` of `example.com` for `clientId`). Anything else gets 400.
 *
 * `requests` has the parameters of every token request in order. `setTokenResponse(fn)` makes the token endpoint answer
 * `fn(normal)` instead, where `normal` is `{ status, body }` as it would have answered (`fn` null: back to normal).
 */
async function startFakeGoogle({ clientId, clientSecret, claims = {} }) {
  const requests = [];
  let login = null;
  let override = null;

  function tokenAnswer(req, params) {
    const verifier = typeof params.code_verifier === 'string' ? params.code_verifier : '';
    const valid =
      req.headers['content-type'] === 'application/x-www-form-urlencoded' &&
      params.grant_type === 'authorization_code' &&
      login !== null &&
      login.clientId === clientId &&
      login.method === 'S256' &&
      typeof params.code === 'string' && params.code !== '' &&
      params.client_id === clientId &&
      params.client_secret === clientSecret &&
      params.redirect_uri === login.redirectUri &&
      crypto.createHash('sha256').update(verifier).digest('base64url') === login.challenge;
    if (!valid) return { status: 400, body: { error: 'invalid_grant' } };
    const token = idToken({
      iss: 'https://accounts.google.com',
      aud: clientId,
      exp: 4102444800, // 2100-01-01
      email: 'a@example.com',
      email_verified: true,
      hd: 'example.com',
      nonce: login.nonce,
      ...claims,
    });
    return { status: 200, body: { id_token: token, refresh_token: 'rt-1' } };
  }

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    let status = 404;
    let type = 'text/plain';
    let body = 'not found';
    if (req.method === 'GET' && url.pathname === '/auth') {
      const query = url.searchParams;
      login = {
        clientId: query.get('client_id'),
        challenge: query.get('code_challenge'),
        method: query.get('code_challenge_method'),
        nonce: query.get('nonce'),
        redirectUri: query.get('redirect_uri'),
      };
      status = 200;
      body = 'sign in';
    } else if (req.method === 'POST' && url.pathname === '/token') {
      const params = Object.fromEntries(new URLSearchParams(await readBody(req)));
      requests.push(params);
      const normal = tokenAnswer(req, params);
      const answer = override ? override(normal) : normal;
      status = answer.status;
      type = 'application/json';
      body = JSON.stringify(answer.body);
    }
    res.writeHead(status, { 'Content-Type': type, Connection: 'close' });
    res.end(body);
  });

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const base = `http://127.0.0.1:${server.address().port}`;
  return {
    endpoints: { authUrl: `${base}/auth`, tokenUrl: `${base}/token` },
    requests,
    setTokenResponse(fn) {
      override = fn;
    },
    close() {
      return new Promise((resolve) => {
        server.close(() => resolve());
        server.closeAllConnections();
      });
    },
  };
}

module.exports = { idToken, startFakeGoogle };
