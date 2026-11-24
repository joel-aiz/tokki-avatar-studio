# Avatar Studio 앱 (Electron 셸)

스튜디오 서버(`tools/studio_server.py`)를 앱 자체의 Python으로 띄우고, 그 화면을 창 하나에 보인다. 창을 닫으면 서버와 그 작업을 모두 끝낸다.
설계: `docs/superpowers/specs/2026-11-24-studio-mac-app-design.md` 3절 · 5절.
디자이너용 설치 · 사용 안내와 작업 내보내기 zip의 대응표는 `docs/studio-app.md`다. 이 파일은 개발 실행 · 빌드 · 셸 동작의 정본이다.

## 개발 실행

```
cd app
npm install        # 처음 한 번 (Node 24, ~/.nvm 사용)
npm start          # 저장소의 .venv와 소스로 스튜디오를 띄우고 창을 연다
npm test           # lib.js의 시험 (node:test)
```

- 개발 실행은 앱 모드(`AVATAR_APP=1`)다. 연기·출시 그룹이 빠진 화면이 나온다.
- 쓰는 곳은 모두 `app/build/` 아래다(git 제외). 디자이너 맥의 `~/Library/Application Support/Avatar Studio`를 건드리지 않는다.
  - 데이터: `app/build/dev-data`, 내보내기: `app/build/dev-exports`, 서버 로그: `app/build/dev-logs/server.log`, Electron 자체 상태: `app/build/dev-electron`
- 저장소에 `.venv`가 없으면(git worktree 등) 창에 「서버를 실행하지 못했습니다 (ENOENT)」가 뜬다.
- 터미널에서 Ctrl+C를 누르면 앱이 서버를 끝내고 닫힌다.

## 빌드 (.dmg)

```
./app/build.sh            # → dist/Avatar Studio-<YYYYMMDD>-<git 짧은 해시>.dmg (커밋하지 않은 변경이 있으면 멈춤)
./app/build.sh --dirty    # 변경이 있어도 빌드, 버전 끝에 -dirty
./app/verify.sh "app/build/electron/mac-arm64/Avatar Studio.app"   # 서명 · 패키지 · 서버 · 들어가면 안 되는 것 · 크기 (build.sh가 마지막에 돌림)
```

- Python은 `python.lock`의 python-build-standalone 배포본이다(처음 한 번 내려받아 `app/build/cache/`에 두고 sha256을 확인). 그 Python에
  `requirements.txt`를 PyPI에서 arm64 휠로만 설치한다. 휠이 없는 패키지가 있으면 빌드가 멈춘다.
- 빌드할 때마다 인터넷이 필요하다. pip가 매번 PyPI에 묻는다. 저장해 두는 것은 Python 압축 파일(`app/build/cache/`)뿐이다.
- 패키지 버전은 `python-constraints.txt`로 고정한다(`pip install -c`). `requirements.txt`가 끌어오는 패키지까지 마지막으로 확인한 앱의 버전이다.
  pip는 이 맥의 설정을 읽지 않는다(`PIP_*` 환경 변수 · `pip.conf` 없이, PyPI만).
  - 버전을 바꿀 때: `requirements.txt`와 `python-constraints.txt`의 그 줄을 고친다 → 빌드하고 앱을 확인한다 → 만든 앱의 Python으로
    `python-constraints.txt`의 패키지 줄을 다시 쓴다(맨 위 주석은 남긴다).
    `"app/build/electron/mac-arm64/Avatar Studio.app/Contents/Resources/python/bin/python3" -I -m pip freeze`
  - 목록에 없는 패키지는 그때의 최신 버전이 들어간다. 다시 쓰면 그 줄이 더해진다.
- 앱에 넣는 소스는 git이 추적하는 `pipeline/`, `tools/*.py`, `catalog/`(연기 모델 데이터 `model_contract/` · `judge_eval/` 제외)뿐이다(`build.sh`의 `keep`).
- 서명은 ad-hoc(`codesign -s -`)이다. 받은 맥에서 처음 열면 「시스템 설정 → 개인정보 보호 및 보안 → 그래도 열기」를 한 번 눌러야 한다.

## 파일

| 파일 | 역할 |
|---|---|
| `main.js` | 창 · 서버 실행과 감시 · 종료 · 메뉴 · 내려받기 |
| `lib.js` | Electron 없이 시험하는 순수 함수: `freePort`, `serverEnv`, `pythonCommand`, `isStudioUrl`, `isOpenableUrl`, `killTree` |
| `preload.js` | 「다시 시작」 단추 하나만 로컬 화면(`file:`)에 연다. 스튜디오 화면에는 아무것도 주지 않는다 |
| `pages/starting.html` · `pages/stopped.html` | 「스튜디오를 켜는 중…」, 「스튜디오 서버가 멈췄습니다」(로그 경로 · 다시 시작) |
| `build.sh` · `verify.sh` · `electron-builder.yml` · `python.lock` · `python-constraints.txt` | .dmg 빌드, 만든 앱 확인, electron-builder 설정(서명 끔, 문서 폴더 권한 문구), 앱의 Python 주소와 sha256, 앱의 Python 패키지 버전 |
| `version.json` | 빌드가 쓴다(저장소에는 없음, `.gitignore`): `{"version": "<YYYYMMDD>-<git 짧은 해시>"}`. 「Avatar Studio 정보」와 서버의 `APP_VERSION`이 읽는다. 개발 실행은 `dev` |

## 동작

- 앱은 하나만 뜬다. 두 번째로 열면 첫 창이 앞으로 온다.
- 서버는 `detached: true`로 자기 프로세스 그룹을 갖는다. 끝낼 때 그룹에 SIGTERM, 3초 뒤 남은 것은 SIGKILL이다(생성 작업, `claude -p` 포함).
- `/viewer.html`이 200 ms마다 답하는지 보고(최대 60초) 답하면 그 주소를 연다. 못 켜면 서버를 끝내고 멈춤 화면을 보인다.
- 서버가 `os.execv`로 다시 실행해도(카탈로그 전환) 프로세스 번호가 그대로라 `exit`가 오지 않는다. 멈춤으로 보지 않는다.
- 창은 `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`. 스튜디오 주소가 아닌 이동 · `window.open`은 막고,
  `http` · `https` · `mailto`만 기본 앱으로 연다.
- 서버 로그: 앱은 `~/Library/Logs/Avatar Studio/server.log`. 10 MB를 넘으면 시작할 때 `server.log.1`로 넘긴다.
- 서버 pid는 로그 폴더의 `server.pid`에 적는다. 앱이 충돌하거나 강제 종료돼 서버가 남았으면, 다음 실행이 서버를 띄우기 전에 그 pid의 명령줄에
  `studio_server.py`가 있는지 보고(`ps -o command=`) 맞으면 그룹째 끝낸다. 서버는 새 포트를 쓰므로 서버 자신의 같은 포트 검사가 못 잡는다.
  pid가 이미 죽었거나 다른 프로그램의 것이면 파일만 지운다. 앱이 서버를 끝낼 때도 파일을 지운다. 파일을 지우지 못하거나 그룹을 끝내지 못하면
  `server.log`에 적고 새 서버를 그대로 띄운다(`lib.reapOrphanOrLog`).
- 서버 환경에서 `ELECTRON_RUN_AS_NODE`, `NODE_OPTIONS`, `PYTHONHOME`, `PYTHONPATH`는 뺀다. `PYTHONNOUSERSITE=1`, `PYTHONUNBUFFERED=1`은 더한다.
- 패키지된 앱의 Electron 상태(Chromium 캐시 등)는 데이터 폴더의 `electron/`에 둔다(개발 실행은 `app/build/dev-electron`).
  데이터 폴더를 지우면 모두 지워진다.
