# 앱 시작 시 구글 로그인 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 패키지된 맥 앱이 구글 로그인(회사 도메인만)을 통과한 뒤에만 스튜디오 서버를 켜게 한다.

**Architecture:** Electron 없이 시험하는 두 모듈을 둔다. `app/auth.js`는 구글 OAuth(기본 브라우저, PKCE, 루프백 콜백)·ID 토큰 검사·키체인 저장·시작 때 재확인이고, `app/gate.js`는 「로그인 전에는 서버를 켜지 않는다」는 흐름(시작·로그인·로그아웃·다시 시작)이다. `main.js`는 이 둘을 Electron에 잇는 얇은 배선이다.

**Tech Stack:** Node(내장 `crypto` · `http` · `fetch`), Electron 45.4.1 `safeStorage`, `node:test`(`cd app && npm test`). 새 npm 패키지는 더하지 않는다.

**Spec:** `docs/superpowers/specs/2026-12-01-app-google-login-design.md`

## Global Constraints

- 커밋·푸시는 하지 않는다(사용자가 요청할 때만). 요청받으면 제목은 `App: sign in with a company Google account before the studio starts`처럼 바뀐 동작을 영어 문장으로 쓴다.
- 새 npm 패키지를 더하지 않는다(내장 `crypto` · `http` · `fetch`와 Electron `safeStorage`).
- scope는 `openid email`뿐. 저장하는 것은 refresh token, 확인한 이메일, `lastVerifiedAt`뿐이다.
- 통과 조건: ID 토큰의 `email_verified`가 true이고, `hd`와 `email`의 도메인이 모두 `domains`에 있다.
- ID 토큰은 토큰 엔드포인트에서 TLS로 직접 받은 것이라 서명 검증 대신 `iss` · `aud` · `exp` · `nonce`와 위 조건을 검사한다.
- 오프라인 허용은 마지막 확인 후 7일(`OFFLINE_GRACE_MS`, 한 곳의 상수).
- 패키지된 앱에서 로그인을 끄는 환경 변수나 옵션은 만들지 않는다. 개발 실행(`!app.isPackaged`)은 `AVATAR_APP_LOGIN=1`일 때만 로그인을 켠다(켜기만 하고 끄는 값은 없다).
- 구글 주소를 바꾸는 환경 변수나 설정은 만들지 않는다(가짜 구글로 우회하는 길이 된다). 시험은 `endpoints` · `fetch`를 인자로 주입한다.
- 로그에는 토큰과 이메일 전체를 남기지 않는다. 결과 코드만 남긴다. 오류 문구에도 `clientSecret` 값이 들어가면 안 된다.
- 설정 파일 `app/auth.config.json`(`{clientId, clientSecret, domains}`)은 git에 올리지 않는다. 견본 `app/auth.config.sample.json`만 올린다.
- 앱 소스 스타일: `'use strict'`, CommonJS, 2칸 들여쓰기, 한 줄 주석은 영어(기존 `lib.js` 관례), 화면 문구는 한국어.

## Review Focus

- 구글이 `invalid_grant`로 거절하면(계정 정지·접근 취소) 저장한 것을 지우고 로그인 화면으로 간다. → Task 3 시험(`rejected`).
- 인터넷이 없을 때: 마지막 확인 후 정확히 7일은 시작, 1ms 넘으면 막고, 시계를 과거로 돌려도(`now < lastVerifiedAt`) 허용하지 않는다. → Task 3 시험(경계 셋).
- 개인 계정(`hd` 없음)·다른 회사·이메일 미인증·`hd`만 맞고 이메일 도메인이 다른 경우는 모두 거절한다. → Task 1 시험(`checkIdToken`).
- 브라우저에서 취소(`access_denied`)·5분 시간 초과·위조된 `state`로 온 콜백: 취소와 시간 초과는 오류로 끝나고, 위조 콜백은 400으로 받되 진짜 로그인은 계속 기다리며, 끝나면 콜백 포트가 닫힌다. → Task 2 시험.
- 설정 오류로 「멈춤」 화면에 간 뒤 「다시 시작」을 눌러도 로그인을 건너뛰지 않고, 로그아웃 뒤에도 마찬가지다. → Task 4 시험(`restart`).
- 키체인을 쓸 수 없거나 저장 파일이 깨졌을 때는 앱이 죽지 않고 로그인 화면으로 간다(키체인을 쓸 수 없으면 저장하지 않는다). → Task 3 시험.

---

### Task 1: 설정 · 로그인 필요 여부 · ID 토큰 검사

**Files:**
- Create: `app/auth.js`, `app/test/auth.test.js`, `app/test/helpers.js`

**Interfaces:**
- Produces (`app/auth.js`): `OFFLINE_GRACE_MS: number`(7일), `GOOGLE: { authUrl, tokenUrl }`(`https://accounts.google.com/o/oauth2/v2/auth`, `https://oauth2.googleapis.com/token`), `class AuthError extends Error { code }`(코드: `config` `claims` `domain` `denied` `timeout` `rejected` `network`),
  `loadConfig(file: string) -> { clientId, clientSecret, domains: string[] }`, `loginRequired(packaged: boolean, env: object) -> boolean`,
  `checkIdToken(idToken: string, { clientId, domains, nonce?, now: number }) -> { email: string }`.
- Produces (`app/test/helpers.js`, 시험 보조, `*.test.js`가 아니라 시험으로 돌지 않는다): `idToken(claims: object) -> string`(서명 없는 `a.<payload>.c` 모양, payload는 base64url JSON).

- [ ] **Step 1: 시험을 쓴다 (`app/test/auth.test.js`)**
  - `loadConfig`: 올바른 파일(`domains: ["Example.COM"]`)은 `domains`가 `["example.com"]`로 소문자가 된다. 파일 없음 · JSON 아님 · `domains` 빈 배열 · `clientId`가 문자열 아님 · `clientSecret` 빈 문자열은 모두 `AuthError`이고 `code === "config"`이며, 오류 `message`에 `clientSecret` 값이 들어 있지 않다.
  - `loginRequired`: `(true, {})`, `(true, { AVATAR_APP_LOGIN: "0" })`, `(true, { AVATAR_APP_LOGIN: "off" })`는 true. `(false, {})`는 false, `(false, { AVATAR_APP_LOGIN: "1" })`는 true.
  - `checkIdToken`은 `now`를 주입한다. 기본 claims: `iss: "https://accounts.google.com"`, `aud: <clientId>`, `exp: (now/1000)+3600`, `email: "a@example.com"`, `email_verified: true`, `hd: "example.com"`.
    - 기본 claims는 `{ email: "a@example.com" }`를 돌려준다. `iss`가 `accounts.google.com`(https 없음)이어도 통과한다. `domains`에 두 번째 도메인이 있고 `hd` · 이메일이 그 도메인이어도 통과한다. 대소문자가 달라도(`HD: "Example.com"`) 통과한다. `nonce`를 안 주면 `nonce` claim을 보지 않는다.
    - `code === "claims"`로 던지는 경우: `iss` 다름, `aud` 다름, `exp`가 지남, `nonce` 불일치(`nonce`를 줬을 때), `email_verified: false`, 토큰이 세 조각이 아님, payload가 JSON이 아님.
    - `code === "domain"`으로 던지는 경우: `hd` 없음(개인 계정), `hd: "other.com"`, `hd`는 맞는데 `email: "a@other.com"`.

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: FAIL(`Cannot find module '../auth'`).

- [ ] **Step 3: `app/auth.js`를 구현한다** — 위 Interfaces의 이름 그대로 `module.exports`한다. `checkIdToken`은 payload만 base64url로 풀어 검사하고, 도메인 비교는 소문자로 한다. `AuthError`의 `message`에는 비밀 값을 넣지 않는다.
  `app/test/helpers.js`에 `idToken`을 둔다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: PASS(실패 0).

---

### Task 2: 구글 로그인 · 재확인 요청 (가짜 구글로 시험)

**Files:**
- Modify: `app/auth.js`, `app/test/helpers.js`
- Test: `app/test/auth.test.js`

**Interfaces:**
- Consumes: Task 1의 `AuthError`, `GOOGLE`, `checkIdToken`, `idToken`.
- Produces (`app/auth.js`):
  - `createPkce(randomBytes = crypto.randomBytes) -> { verifier, challenge, state, nonce }` (base64url. `challenge`는 `verifier`의 SHA-256 base64url)
  - `loginUrl({ config, redirectUri, pkce, endpoints = GOOGLE }) -> string` (`client_id` · `redirect_uri` · `response_type=code` · `scope=openid email` · `code_challenge` · `code_challenge_method=S256` · `state` · `nonce` · `access_type=offline` · `prompt=consent select_account` · `hd`는 `domains`가 하나일 때만)
  - `loginWithBrowser({ config, openBrowser: (url) => void, fetch, now: () => number, endpoints = GOOGLE, timeoutMs = 300000, randomBytes }) -> Promise<{ refreshToken, email, verifiedAt }>`
  - `refreshLogin({ config, refreshToken, fetch, now: () => number, endpoints = GOOGLE }) -> Promise<{ email, verifiedAt }>`
- Produces (`app/test/helpers.js`): `startFakeGoogle({ clientId, clientSecret, claims? }) -> Promise<{ endpoints, requests: object[], setTokenResponse(fn), close() }>` — 127.0.0.1의 가짜 토큰 엔드포인트. 로그인 요청이 오면 `code_verifier`의 SHA-256이 로그인 주소에서 받은 `code_challenge`와 같은지, `client_id` · `client_secret` · `redirect_uri`가 맞는지 확인하고 `{ id_token, refresh_token: "rt-1" }`을 준다(`id_token`의 `nonce`는 로그인 주소의 것).

- [ ] **Step 1: 시험을 쓴다 (`app/test/auth.test.js`)**
  - `createPkce`: `challenge === base64url(sha256(verifier))`, `verifier`는 43~128자 `[A-Za-z0-9_-]`, 두 번 부르면 `state`가 다르다.
  - `loginUrl`: 위 파라미터가 모두 있고, `domains`가 둘이면 `hd`가 없고 하나면 `hd`가 있다.
  - `refreshLogin`(가짜 `fetch`로): 성공은 `{ email, verifiedAt: now() }`를 돌려주고 요청 본문에 `grant_type=refresh_token` · `client_id` · `client_secret` · `refresh_token`이 있다. 응답 400 `{ error: "invalid_grant" }`는 `code === "rejected"`, `fetch`가 던지면 `"network"`, 응답 503은 `"network"`, 다른 도메인 계정의 ID 토큰은 `"domain"`.
  - `loginWithBrowser`(`startFakeGoogle`와 실제 루프백 서버로): `openBrowser`가 받은 주소로 시험이 브라우저처럼 콜백(`redirect_uri?code=c1&state=<주소의 state>`)을 `fetch`하면 `{ refreshToken: "rt-1", email, verifiedAt }`를 돌려주고, 브라우저 쪽 응답은 200이며 본문에 「로그인되었습니다」가 있다. 끝난 뒤 그 포트에 연결하면 실패한다(서버가 닫힘).
    - 틀린 `state`의 콜백은 400을 받고, 이어서 맞는 콜백을 보내면 로그인이 끝난다. `/oauth2/callback`이 아닌 경로는 404.
    - `error=access_denied` 콜백은 `code === "denied"`. `timeoutMs: 50`에 콜백이 없으면 `"timeout"`이고 포트가 닫힌다. 토큰 응답에 `refresh_token`이 없으면 `"claims"`. 다른 도메인 계정은 `"domain"`. 토큰 엔드포인트가 400이면 `"rejected"`.

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: 새 시험 FAIL(`createPkce is not a function` 등), Task 1 시험은 그대로 PASS.

- [ ] **Step 3: 구현한다 (`app/auth.js`, `app/test/helpers.js`)** — 위 Interfaces의 시그니처 그대로. 콜백 서버는 `127.0.0.1`의 빈 포트(`listen(0)`)에서 `/oauth2/callback`만 받고, 한 번 성공하거나 오류로 끝나거나 시간이 지나면 닫는다. 토큰 요청은 `application/x-www-form-urlencoded`.
  응답 처리: 토큰 엔드포인트 4xx는 `rejected`, 5xx · `fetch`가 던짐은 `network`, `id_token`이 `checkIdToken`에서 실패하면 그 오류를 그대로 던진다. `nonce`는 로그인에서만 검사한다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: PASS(실패 0).

---

### Task 3: 키체인 저장소와 시작 때 재확인

**Files:**
- Modify: `app/auth.js`
- Test: `app/test/auth.test.js`

**Interfaces:**
- Consumes: Task 2의 `refreshLogin`, Task 1의 `AuthError` · `OFFLINE_GRACE_MS`.
- Produces (`app/auth.js`):
  - `createStore({ file: string, safeStorage }) -> { canPersist: boolean, load(): { refreshToken, email, lastVerifiedAt } | null, save(state): void, clear(): void }` — `safeStorage`는 Electron의 것과 같은 모양(`isEncryptionAvailable()`, `encryptString(s) -> Buffer`, `decryptString(b) -> string`). 파일에는 암호화한 JSON만 쓴다.
  - `startupCheck({ config, store, fetch, now: () => number, endpoints = GOOGLE, log = () => {} }) -> Promise<{ state: "ok", email } | { state: "login", reason: "none" | "rejected" | "domain" | "claims" } | { state: "offline" }>`

- [ ] **Step 1: 시험을 쓴다 (`app/test/auth.test.js`)**
  - `createStore`(임시 폴더, 가짜 `safeStorage`: `encryptString: (s) => Buffer.from("enc:" + s)`, `decryptString: (b) => b.toString().slice(4)`): `save` 뒤 `load`가 같은 값을 돌려준다. 파일 내용에 refreshToken 글자가 평문으로 없다. `clear` 뒤 `load`는 null. 파일이 없거나, 내용이 깨졌거나, `refreshToken`이 없는 JSON이면 `load`는 null(던지지 않는다).
  - `isEncryptionAvailable()`이 false이면 `canPersist === false`이고 `save`는 파일을 만들지 않으며 `load`는 null.
  - `startupCheck`(가짜 `fetch`와 가짜 저장소 · 시계): 저장된 것이 없으면 `{ state: "login", reason: "none" }`. 성공이면 `{ state: "ok", email }`이고 저장소의 `lastVerifiedAt`이 `now()`로 바뀐다. `invalid_grant`면 `{ state: "login", reason: "rejected" }`이고 `store.clear`가 불렸다. 다른 도메인이면 `reason: "domain"`이고 `clear`가 불렸다.
  - 네트워크 오류(`fetch`가 던짐): `now - lastVerifiedAt`이 정확히 `OFFLINE_GRACE_MS`면 `{ state: "ok", email: <저장된 이메일> }`, 1ms 넘으면 `{ state: "offline" }`(저장소는 지우지 않는다), `now < lastVerifiedAt`(시계를 과거로 돌림)이면 `{ state: "offline" }`.
  - `log`로 간 모든 줄에 refreshToken 글자와 이메일 전체가 없다(결과 코드만).

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: 새 시험 FAIL(`createStore is not a function`), 앞의 시험은 PASS.

- [ ] **Step 3: 구현한다 (`app/auth.js`)** — 시그니처는 위 그대로. `startupCheck`는 `AuthError`의 `code`로 가른다: `network`만 오프라인 규칙, `rejected` · `domain` · `claims`는 `store.clear()` 뒤 `login`. `AuthError`가 아닌 오류는 그대로 던진다. 오프라인 허용 판정은 `0 <= now - lastVerifiedAt <= OFFLINE_GRACE_MS`.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `cd app && node --test test/auth.test.js`
Expected: PASS(실패 0).

---

### Task 4: 로그인 흐름 (`gate.js`)

**Files:**
- Create: `app/gate.js`, `app/test/gate.test.js`

**Interfaces:**
- Consumes: Task 1~3의 `AuthError` 모양(`code`)과 `startupCheck` 결과 모양.
- Produces (`app/gate.js`): `createGate({ required: boolean, loadConfig: () => config, store, check: (config) => Promise<StartupResult>, loginWithBrowser: (config) => Promise<{ refreshToken, email, verifiedAt }>, startServer: () => Promise<void>, stopServer: () => Promise<void>, restartServer: () => Promise<void>, show: { starting(), login({ reason?, offline?, error? }), stopped(message) }, log: (line) => void })
  -> { begin(): Promise<void>, login(): Promise<void>, logout(): Promise<void>, restart(): Promise<void> }`
  - `begin`: `required`가 false면 `startServer()`만. true면 `show.starting()` → `loadConfig()`(던지면 `show.stopped("로그인 설정을 읽지 못했습니다")`) → `check(config)`: `ok`면 로그인된 것으로 기억하고 `startServer()`, `login`이면 `show.login({ reason })`, `offline`이면 `show.login({ offline: true })`. 서버는 `ok` 전에는 켜지 않는다. `begin`이 이미 도는 중이면 두 번째 호출은 무시한다.
  - `login`: 이미 로그인 중이면 무시. `loadConfig()`로 설정을 읽고(던지면 `show.stopped`) `loginWithBrowser(config)` → `store.save({ refreshToken, email, lastVerifiedAt: verifiedAt })` → 로그인된 것으로 기억 → `show.starting()` → `startServer()`. `AuthError`면 `show.login({ error: e.code })`.
  - `logout`: `stopServer()` → `store.clear()` → 로그인 안 된 것으로 기억 → `show.login({})`.
  - `restart`: `required`이고 아직 로그인이 안 됐으면 `begin()`, 아니면 `restartServer()`.

- [ ] **Step 1: 시험을 쓴다 (`app/test/gate.test.js`)** — 가짜(호출 기록) `store` · `check` · `loginWithBrowser` · `startServer` · `show` 등으로:
  - `required: false`: `begin`은 `startServer` 한 번, `check` · `show.login` 없음.
  - `required: true`: `check`가 `{ state: "ok" }`면 `startServer` 한 번, `{ state: "login", reason: "none" }`이면 `show.login({ reason: "none" })`이고 `startServer`는 불리지 않는다, `{ state: "offline" }`이면 `show.login({ offline: true })`. `loadConfig`가 던지면 `show.stopped`가 불리고 `startServer`는 아니다.
  - `begin`을 동시에 두 번 부르면 `check`는 한 번.
  - `login()`: 성공이면 `store.save`에 `{ refreshToken, email, lastVerifiedAt }`가 가고 `startServer`가 불린다. `AuthError("denied")`면 `show.login({ error: "denied" })`이고 `startServer`는 아니다. 로그인 중에 `login()`을 또 부르면 `loginWithBrowser`는 한 번.
  - `restart()`: 로그인 전(설정 오류로 멈춤 화면에 간 뒤)에는 `check`가 불리고 `restartServer`는 아니다. 로그인 뒤에는 `restartServer`가 불리고 `check`는 아니다. `required: false`면 늘 `restartServer`.
  - `logout()`: `stopServer` → `store.clear` → `show.login({})` 순서이고, 그 뒤 `restart()`는 다시 `check`를 거친다.

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `cd app && node --test test/gate.test.js`
Expected: FAIL(`Cannot find module '../gate'`).

- [ ] **Step 3: `app/gate.js`를 구현한다** — 위 Interfaces의 이름과 동작 그대로. Electron과 `auth.js`를 `require`하지 않는다(모두 인자로 받는다). `log`에는 결과 코드만 쓴다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `cd app && node --test test/gate.test.js`
Expected: PASS(실패 0).

---

### Task 5: Electron 배선과 로그인 화면

**Files:**
- Modify: `app/lib.js`(+ `module.exports`), `app/main.js`, `app/preload.js`
- Create: `app/pages/login.html`
- Test: `app/test/lib.test.js`

**Interfaces:**
- Consumes: Task 1~4의 `auth.loginRequired` · `loadConfig` · `createStore` · `startupCheck` · `loginWithBrowser`와 `createGate`.
- Produces: `lib.isAppPage(url: string | undefined, pagesDir: string, name: string) -> boolean` — `url`이 `pagesDir/name`의 `file:` 주소(뒤에 `?query`는 허용)일 때만 true. 기존 `shell:restart`의 인라인 확인은 건드리지 않는다.
- Produces: 로그인 화면 → 메인 IPC `shell:login`, `shell:retry`(`preload.js`가 `file:` 페이지에만 `window.avatarShell.login()` · `retry()`로 노출).

- [ ] **Step 1: `isAppPage` 시험을 쓴다 (`app/test/lib.test.js`)** — `pagesDir = "/x/pages"`: `pathToFileURL("/x/pages/login.html").href`와 그 뒤에 `?reason=none`을 붙인 주소는 true. `login.html`이 아닌 이름(`stopped.html`), `file:///tmp/login.html`, `file:///x/pages/../login.html`, `http://127.0.0.1:1/login.html`, `undefined`, 빈 문자열은 false.

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `cd app && node --test test/lib.test.js`
Expected: 새 시험 FAIL(`lib.isAppPage is not a function`).

- [ ] **Step 3: `lib.isAppPage`를 구현하고 시험이 통과하는지 본다**

Run: `cd app && node --test test/lib.test.js`
Expected: PASS(실패 0).

- [ ] **Step 4: `app/pages/login.html`을 만든다** — `stopped.html`과 같은 틀(같은 CSP, 색, 글꼴). 주소의 `?reason=` · `?offline=1` · `?error=`를 읽어 **고정된 한국어 문구 표**에서 글을 고르고 `textContent`로만 넣는다(주소의 글을 그대로 쓰지 않는다). 단추 하나: 평소 「구글로 로그인」(`avatarShell.login()`, 누르면 비활성화하고 「브라우저에서 로그인을 마치세요」를 보임), `offline`이면 「다시 시도」(`avatarShell.retry()`). 문구 표의 키: `reason` = `none` · `rejected` · `domain` · `claims`, `error` = `denied` · `timeout` · `network` · `rejected` · `claims` · `domain`, 그 밖의 값은 일반 안내. 문구는 만드는 사람이 정한다(스펙 「빌더에게 남긴 것」).

- [ ] **Step 5: `app/preload.js`를 고친다** — 지금 `file:` 페이지에 주는 `restart`에 더해 `login: () => ipcRenderer.send('shell:login')`, `retry: () => ipcRenderer.send('shell:retry')`.

- [ ] **Step 6: `app/main.js`를 고친다**
  - `const LOGIN = auth.loginRequired(app.isPackaged, process.env)`. `config`는 `auth.loadConfig(path.join(__dirname, 'auth.config.json'))`(`gate`의 `loadConfig`), 저장소는 `auth.createStore({ file: path.join(app.getPath('userData'), 'auth.json'), safeStorage })`, `check`는 `startupCheck({ config, store, fetch, now: Date.now, log })`, `loginWithBrowser`는 `openBrowser: shell.openExternal`을 준 것. `log`는 `appendLog('[auth <ISO 시각>] ' + line + '\n')`.
  - `show.starting` = `showPage('starting')`, `show.login(q)` = `showPage('login', q)`(`loadFile`의 `query`는 문자열 값만 받으므로 `offline: true`는 `'1'`로 바꿔 준다), `show.stopped` = `showStopped`.
  - `app.whenReady()` 안의 `return startServer()`를 `return gate.begin()`으로 바꾼다.
  - IPC: `shell:login` → `gate.login()`, `shell:retry` → `gate.begin()`. 둘 다 `lib.isAppPage(event.senderFrame?.url, PAGES, 'login.html')`가 아니면 무시한다. 기존 `shell:restart`는 `restartServer()` 대신 `gate.restart()`를 부른다(그 확인은 그대로).
  - 메뉴: `LOGIN`일 때만 「Avatar Studio」 메뉴에 「로그아웃」(`click: () => gate.logout()`)을 `quit` 앞에 구분선과 함께 둔다.
  - 개발 실행(`LOGIN` false)은 지금과 똑같이 시작한다.

- [ ] **Step 7: 확인한다**

Run: `cd app && node --check main.js && node --check preload.js && npm test`
Expected: 오류 없이 끝나고 `npm test`가 모두 PASS. (Electron 창의 실제 동작은 도메인 · 클라이언트 값을 받은 뒤 사용자와 확인한다: 스펙 「제약」.)

---

### Task 6: 빌드 · 검증 · 문서

**Files:**
- Modify: `.gitignore`, `app/electron-builder.yml`, `app/build.sh`, `app/verify.sh`, `docs/studio-app.md`, `app/README.md`
- Create: `app/auth.config.sample.json`

- [ ] **Step 1: 견본과 gitignore** — `app/auth.config.sample.json`: `{ "clientId": "<번호>.apps.googleusercontent.com", "clientSecret": "<구글 클라이언트 비밀>", "domains": ["example.com"] }`. `.gitignore`의 앱 문단(`app/version.json` 줄 뒤)에 `app/auth.config.json`을 더하고 주석에 「the sign-in settings (a secret of the company: the sample is auth.config.sample.json)」를 적는다.
  확인: `git check-ignore -v app/auth.config.json`이 그 줄을 가리키고, `git check-ignore app/auth.config.sample.json`은 아무것도 안 낸다.

- [ ] **Step 2: `app/electron-builder.yml`의 `files`** — `auth.js` · `gate.js` · `auth.config.json`을 더한다.

- [ ] **Step 3: `app/build.sh`** — 전제 확인(`app/node_modules` 줄 바로 뒤, 작업 트리 확인 앞)에 둘을 더한다: `app/auth.config.json`이 없으면 `die "app/auth.config.json이 없습니다 (로그인 설정: docs/studio-app.md 「로그인 설정」)"`, 있으면 `(cd "$APPDIR" && node -e "require('./auth').loadConfig('auth.config.json')")`가 실패할 때 `die "app/auth.config.json이 올바르지 않습니다 (clientId · clientSecret · domains)"`(내용은 출력하지 않는다). 머리 주석의 단계 목록에도 한 줄 더한다.
  확인(커밋하지 않은 변경이 있는 지금은 설정 확인이 없으면 「작업 트리」 단계에서 멈추므로 실제 빌드가 시작되지 않는다):
  Run: `bash -n app/build.sh && ./app/build.sh 2>&1 | head -4`
  Expected: 첫 오류 줄이 `build: app/auth.config.json이 없습니다 ...`(「작업 트리」 단계에 가기 전).

- [ ] **Step 4: `app/verify.sh`** — `(d)` 뒤에 `(f) login` 구간을 더한다: `app.asar`의 파일 목록(기존 asar 헤더 읽는 Python과 같은 방식)에 `auth.js` · `gate.js` · `auth.config.json` · `pages/login.html`이 모두 있는지 보고, 하나라도 없으면 `fail "app.asar has no <이름>"`, 모두 있으면 `pass`. 설정 파일의 내용은 읽거나 출력하지 않는다.
  확인(로그인 이전에 만든 앱으로 시험하면 이 구간은 실패해야 한다):
  Run: `bash -n app/verify.sh && ./app/verify.sh "app/build/electron/mac-arm64/Avatar Studio.app" 2>&1 | grep -E "app.asar has no|verify:"`
  Expected: `FAIL  app.asar has no auth.js`(네 개) 와 `== verify: FAILED`. (이 앱은 로그인 이전 빌드다. 새 빌드가 통과하는 것은 Step 6.)

- [ ] **Step 5: 문서**
  - `docs/studio-app.md`: 디자이너용 4절에 로그인 안내 항목(처음 열면 구글 로그인, 회사 계정만, 한 번 하면 기억, 인터넷 없이도 마지막 확인 후 7일, 메뉴 「로그아웃」, 새 버전 첫 실행에서 키체인 접근을 물으면 「항상 허용」), 5절 표에 `electron/auth.json`(로그인 기억, 암호화됨). 개발자용에 새 절 「17. 로그인 설정」: `app/auth.config.json`(견본, 값은 구글 클라이언트 유형 Desktop · 비밀은 구글 문서상 비밀이 아니나 앱 안에 들어가므로 커밋하지 않음), 흐름, **한계(앱 파일을 고치거나 묶음의 Python으로 서버를 직접 돌리면 우회할 수 있다)**, 개발 실행은 `AVATAR_APP_LOGIN=1`일 때만 로그인, 12절 빌드 설명에 설정 파일이 필요하다는 것, 16절 시험 표에 `app/test/auth.test.js` · `gate.test.js` 줄, 화면 확인 목록(깨끗한 맥)에 「로그인 · 로그아웃 · 다시 열어 로그인 유지 · 키체인 물음」 추가.
  - `app/README.md`: 「동작」과 「파일」에 시작 순서(로그인 → 서버)와 새 파일(`auth.js` · `gate.js` · `pages/login.html` · `auth.config.json`)을 더한다.

- [ ] **Step 6: 전체 확인**

Run: `cd app && npm test` 그리고 `.venv/bin/python -m pytest tests/test_app_paths.py tests/test_app_mode.py -q`(저장소 루트에서)
Expected: 모두 PASS.
선택(네트워크 필요, 약 10분, 사용자에게 먼저 알린다): 로그인 설정에 가짜 값을 넣은 임시 `app/auth.config.json`으로 `./app/build.sh --dirty`를 돌려 `verify.sh`의 `(f) login`이 통과하는지 본다. 이 빌드는 가짜 설정이라 배포하지 않으며, 임시 설정 파일과 `dist/*-dirty.dmg`는 사용자에게 알린 뒤 정리한다.
