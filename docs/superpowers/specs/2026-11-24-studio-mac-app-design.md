# 스튜디오 맥 앱 설계

2026-11-24 · 상태: 사용자 확인 대기

## 1. 목적

사내 디자이너 몇 명이 저장소 · Python · 터미널 없이 스튜디오를 쓰게 한다. `.dmg` 하나를 받아 응용 프로그램 폴더에 넣고, 앱을 열면
창 하나에 지금 스튜디오 화면이 뜬다. 디자이너들은 아직 저장소 버전(`./studio.sh`)을 쓰지 않으므로, 앱에서 마스터 카탈로그를 처음
불러오는 것으로 시작한다.

## 2. 목표 · 목표 아님 · 실패로 볼 것

목표
- 맥에 설치하는 앱 하나. 앱 자체 창(Chrome 엔진, Electron)에 스튜디오 화면이 뜨고, 창을 닫으면 서버와 그 작업도 모두 끝난다.
- 받는 맥에 아무것도 따로 설치하지 않는다: Python과 패키지(`requirements.txt`의 9개), 화면 엔진이 앱 안에 있다.
- 보이는 탭: 아바타 그룹(편집 · 세트), 움직임 그룹(아바타 · 헤어 · 악세사리 · 바디템 · 리깅 · 히스토리). 상단의 카탈로그 메뉴와 설정 메뉴.
- 작업(카탈로그 버전, 모션 조각, 만든 모션, 세트, 시안, 설정 · API 키)은 앱 밖의 사용자 폴더에 남아, 앱을 새 버전으로 바꿔도 이어진다.
- 「작업 내보내기」: 디자이너가 만든 설정과 모션을 zip 하나로 묶어 개발자에게 넘긴다(8.1절, 사용자 결정 2026-11-24).
- 지원하는 맥: Apple Silicon, macOS 14 이상(사용자 확인: 디자이너 맥이 모두 해당. 고정된 numpy · scipy 휠이 macOS 14 이상이다).

목표 아님
- 연기 그룹(액팅 · 채팅), 출시 그룹(점검 · 패키지), 움직임 그룹의 모아보기, 움직임 > 아바타 탭의 「점검」 단추와 점검 배지. 앱에서는 보이지 않고 쓸 수 없다.
- Apple Developer ID 서명 · 공증, 인텔 맥, macOS 13 이하, 자동 업데이트, Windows.
- 저장소 버전에서 하던 작업을 앱으로 옮기는 기능. 내보낸 작업을 앱이나 저장소로 다시 들여오는 기능.
- 에셋 주소 설정 화면: 마스터 카탈로그의 에셋은 S3 주소다(사용자 확인). 지금 불러오기 그대로 받는다.

실패로 볼 것
- 저장소의 `./studio.sh`가 달라지는 것(모든 탭, 같은 저장 경로, 같은 시험 결과).
- 앱이 자기 묶음(`Avatar Studio.app`) 안에 파일을 쓰는 것. 응용 프로그램 폴더의 앱은 쓸 수 없는 곳이고, 새 버전을 덮어 설치하면 작업이 사라진다.
- 받는 맥에 Python, Homebrew, Node 같은 설치를 요구하는 것(「이 맥의 Claude Code」 방식만 예외: 그 방식을 고를 때 안내한다).
- API 키가 로그 · 앱 묶음 · 오류 문구에 들어가는 것(지금 규칙 그대로).

## 3. 사용자가 보는 것

설치 · 처음 열기
1. `Avatar Studio-<버전>.dmg`를 열고 앱을 응용 프로그램 폴더로 끌어 넣는다.
2. 처음 열면 맥이 「확인되지 않은 개발자」로 막는다. 함께 주는 안내문대로 「시스템 설정 → 개인정보 보호 및 보안 → 그래도 열기」를 한 번 누른다
   (서명 · 공증이 없어서다. 안내문에 막혔을 때의 대안도 적는다).
3. 창이 뜨고 서버가 준비되는 동안 「스튜디오를 켜는 중…」을 보인다. 준비되면 「카탈로그 없음 · 카탈로그 불러오기」 화면이 나온다(1단계 그대로).

쓰는 중
- 화면과 동작은 저장소 스튜디오의 같은 탭과 같다. 다른 점만 적는다.
- 탭 줄에 연기 · 출시 그룹이 없고, 움직임 그룹에 모아보기가 없다.
- 카탈로그 전환은 지금처럼 서버가 스스로 다시 켜지고 페이지가 새로 읽힌다(창은 그대로).
- 「Lottie 내보내기」 · GIF는 `~/Documents/Avatar Studio/Exports/<날짜_NN>/`에 쓰고, 「Finder에서 보기」가 그 파일을 보인다.
- 세트 파일 내보내기처럼 브라우저가 내려받던 것은 저장 창이 뜬다.
- 바깥 주소로 가는 링크는 기본 브라우저로 연다. 앱 창은 스튜디오 주소만 보인다.
- 서버가 예기치 않게 멈추면 창에 「스튜디오 서버가 멈췄습니다」, 로그 파일 위치, 「다시 시작」을 보인다.

앱 정보: 메뉴의 「Avatar Studio 정보」에 앱 버전(만든 날짜와 커밋)을 보인다. 문제를 말할 때 이 값을 쓴다.

## 4. 접근 방법 (정한 것)

| 방법 | 내용 | 결정 |
|---|---|---|
| A. 기본 브라우저를 여는 앱 | 서버만 띄우고 Safari/Chrome 탭을 연다 | 뺌: 사용자가 앱 자체 창을 고름 |
| B. 앱 창 + 맥 내장 엔진(WebKit, pywebview 등) | 작다 | 뺌: 화면을 Chrome에서 만들고 시험해 와서 Lottie · 파일 고르기 · 내려받기 · 확인 창을 다시 맞춰야 한다 |
| C. 앱 창 + Chrome 엔진(Electron) + 앱 안의 Python | 시험해 온 엔진 그대로, 앱이 크다 | **사용자가 고름** |

Python을 앱에 넣는 방법
- PyInstaller 같은 「한 실행 파일로 얼리기」는 맞지 않는다. 서버가 작업마다 `sys.executable`로 파이프라인 스크립트(`pipeline/catalog_rig.py` 등)를
  따로 실행하고, 생성 작업은 프로세스를 여럿 띄운다. 얼린 실행 파일은 다른 `.py`를 실행하지 못한다.
- 그래서 **옮겨 놓아도 동작하는 Python 배포본**(python-build-standalone, 3.12, aarch64-apple-darwin, install_only)을 앱에 넣고, 그 안에
  `requirements.txt`(pytest 빼고)를 설치하고, 저장소의 소스를 그대로 넣는다. 서버는 저장소에서와 같은 방식으로 돈다.

## 5. 구성

```
Avatar Studio.app/Contents/
  MacOS/Avatar Studio              Electron
  Resources/app.asar               창 · 서버 관리 (app/ 폴더의 Electron 코드)
  Resources/python/                Python 3.12 배포본 + 패키지
  Resources/studio/                저장소 소스의 복사본: pipeline/, tools/studio_server.py와 그것이 읽는 도구, catalog/(설정 · 스튜디오 화면), ...
```

Electron(주 프로세스)이 하는 일
- 앱이 하나만 뜨게 한다(두 번째로 열면 첫 창을 앞으로).
- 빈 포트를 하나 골라 `Resources/python/bin/python3 Resources/studio/tools/studio_server.py --port <포트>`를 띄운다. 환경:
  `AVATAR_APP=1`, `AVATAR_DATA_DIR=~/Library/Application Support/Avatar Studio`, `AVATAR_OUTPUT_DIR=~/Documents/Avatar Studio/Exports`,
  `PYTHONDONTWRITEBYTECODE=1`. 서버의 표준 출력 · 오류는 `~/Library/Logs/Avatar Studio/server.log`.
- 서버가 답하면 창이 `http://127.0.0.1:<포트>/viewer.html`을 연다. 서버는 127.0.0.1에만 묶인다(지금 그대로). 모션 만들기 엔드포인트의
  `Origin` 검사는 이 주소라 그대로 통과한다.
- 카탈로그 전환에서 서버는 `os.execv`로 자기 자신을 다시 실행한다(프로세스 번호 그대로). Electron은 이것을 멈춤으로 보지 않는다. 페이지는 지금처럼
  `/api/catalogs`를 물으며 기다렸다가 새로 읽는다.
- 창을 닫거나 앱을 끝내면 서버와 그 자식 프로세스(생성 작업, `claude -p`)를 모두 끝낸다(프로세스 그룹). 맥에서도 창을 닫으면 앱이 끝난다.
- 서버가 예기치 않게 끝나면 3절의 화면을 보인다.

## 6. 데이터 폴더

- 새 환경 변수 `AVATAR_DATA_DIR` 하나가 「쓰는 곳」의 뿌리다. 없으면 저장소 뿌리(`ROOT`)라서 저장소 스튜디오는 지금과 똑같다.
- 앱은 `~/Library/Application Support/Avatar Studio/`를 준다. 그 아래에 지금 저장소 뿌리 아래에 쓰던 것이 같은 이름으로 생긴다:
  `catalogs/`, `build/`(시안 · 아이템 버전 · 가져온 Lottie · 생성 작업 폴더 · 그림 조각 · 사용 기록 · 걸린 시간 기록), `user_motions/`, `sets/`, `.env.local`.
- 이미 있는 환경 변수(`AVATAR_CATALOGS_DIR`, `AVATAR_SETS_DIR`, `AVATAR_USER_MOTIONS_DIR`, `AVATAR_OUTPUT_DIR`, `AVATAR_*_DRAFTS_DIR` 등)는 지금처럼
  가장 먼저 쓴다(시험이 쓰는 중).
- 「쓰는 곳」을 정하는 코드는 한 곳(예: `pipeline/app_paths.py`의 `data_root()`)이다. 지금 `ROOT / "build"`, `ROOT / "output"`, `ROOT / ".env.local"`,
  `ROOT / "user_motions"`, `ROOT / "sets"`, `ROOT / "catalogs"`처럼 저장소 뿌리에 쓰는 곳은 모두 이것을 거친다. 읽기 전용 소스(`pipeline/`, `catalog/`의 화면 · 설정)는
  그대로 `ROOT`에서 읽는다.
- git의 `catalog/` 설정 가운데 **스튜디오가 쓰는 파일**(예: `catalog/motion_types.json`, 앱에 남는 탭이 저장하는 그 밖의 것)은, 데이터 폴더에
  없으면 처음에 `catalog/`에서 복사해 두고 그 복사본을 읽고 쓴다. 저장소에서는 지금처럼 `catalog/`의 파일을 쓴다. 어떤 파일이 해당하는지는 만드는
  사람이 남는 탭의 쓰기를 모두 찾아 정한다(7절 시험이 확인한다).
- (내가 정한 것) 그런 파일은 처음 **저장할 때** 데이터 폴더로 복사하고, 읽을 때는 데이터 폴더에 없으면 `catalog/`의 파일을 읽는다. 그래서 디자이너가 저장한
  적 없는 설정은 새 앱 버전의 시작 설정을 따른다. 지금 확인된 것은 `catalog/motion_types.json` 하나다.
- 데이터 폴더의 첫 카탈로그 불러오기는 1단계 그대로다: `accessory_parts.json` · `hair_motion.json`을 git의 `catalog/`에서 복사해 시작한다.
- 예전 구조 옮기기(`catalog_store.migrate_legacy`)는 앱에서 하지 않는다(`AVATAR_DATA_DIR`가 있으면 건너뜀).

## 7. 앱에서 빼는 탭

- 서버가 `AVATAR_APP=1`이면 페이지에 앱 모드임을 알린다(예: `/viewer-data.js` 또는 작은 값 하나). 페이지는 연기 · 출시 그룹과 모아보기 단추를 그리지 않는다.
  저장된 마지막 탭이 그중 하나면 편집 탭으로 연다.
- 움직임 > 아바타 탭의 「점검」 단추(`btn-check-motions`)와 모션 카드의 점검 배지도 앱 모드에서 그리지 않는다(사용자 결정). 이 점검은
  `pipeline/checks.py` → `node tools/render_server.js` → 설치된 Chrome으로 그려서, 받는 맥에 Node와 Chrome을 요구하기 때문이다.
- 그 기능들만 쓰는 엔드포인트(`/api/acting*`, `/api/chat*`, `/api/checks`, 점검 탭 · 패키지 · `/lab/joints/` 등)는 앱 모드에서 404로 답한다. 남는 탭이
  함께 쓰는 엔드포인트는 그대로 둔다. 어느 것이 어느 쪽인지는 만드는 사람이 화면 코드를 보고 정하고, 목록을 문서에 남긴다.
- 앱에는 Node · Chrome · puppeteer(`tools/render_server.js`, `tools/node_modules/`)가 들어가지 않는다. 남는 탭의 어떤 흐름도 이것을 부르지 않아야 한다
  (10절 시험이 확인한다).
- 앱에는 `llama-server` · 연기 모델 · Rust 엔진 빌드 · 점검 도구(`tools/check_all.py` 등) · `tools/joint_split/`이 필요 없다. 남는 탭이 import하거나
  실행하지 않는 소스는 앱에 넣지 않아도 된다(넣어도 쓰지 않으면 문제없다. 크기만 늘어난다).

## 8. 모션 만들기 AI

- 설정 메뉴(API 키 / 이 맥의 Claude Code)는 그대로다. 저장은 데이터 폴더의 `.env.local`이다.
- Finder에서 연 앱은 터미널의 `PATH`를 물려받지 않는다. 「이 맥의 Claude Code」는 `claude`를 로그인 셸의 `PATH`와 흔한 설치 위치(`~/.local/bin`,
  `/opt/homebrew/bin`, `/usr/local/bin`, `~/.claude/local`, nvm 경로)에서 찾는다. 없으면 설정 화면이 「이 맥에서 Claude Code를 찾지 못했습니다. API 키
  방식을 쓰거나 Claude Code를 설치하세요」를 보인다.

## 8.1 작업 내보내기 (사용자 결정 2026-11-24)

- 상단의 「설정」 옆 「작업 내보내기」 단추(앱과 저장소 스튜디오 모두). 누르면 확인 없이 zip 하나를 만들고 Finder에서 보인다.
- 위치: `AVATAR_OUTPUT_DIR` 아래 `work-<날짜_NN>.zip`(앱: `~/Documents/Avatar Studio/Exports/`, 저장소: `output/`).
- 담는 것:
  - `manifest.json`: 앱 버전(저장소면 git 해시), 만든 시각, 지금 카탈로그 버전(폴더 이름 · `version`), 담은 파일 목록.
  - 지금 카탈로그 버전의 `accessory_parts.json`, `hair_motion.json`, `reviewed.json`(있으면).
  - 스튜디오가 쓰는 설정의 데이터 폴더 복사본(`motion_types.json` 등, 6절. 저장한 적이 있을 때만).
  - 디자이너가 만든 모션 `user_motions/*.json`(휴지통 `.trash/` 제외), 세트 `sets/*.json`.
- 담지 않는 것: API 키 · `.env.local`, 카탈로그 · 에셋, 모션 조각(`rigged/`), 시안 · 버전 기록(`build/`). 담기 전에 파일 이름과 내용에 `.env.local`의 값이
  들어 있지 않은지 보지 않는다: 담는 파일은 설정 json과 모션 json뿐이라 키가 들어갈 곳이 없다.
- 개발자가 이 zip을 저장소에 어떻게 반영하는지는 문서로만 안내한다(어느 파일이 저장소의 어느 파일에 대응하는지). 자동 들여오기는 만들지 않는다.

## 9. 빌드 (개발자 맥에서)

- 명령 하나: 예: `./app/build.sh` → `dist/Avatar Studio-<버전>.dmg`.
  1. 정해 둔 python-build-standalone 릴리스를 내려받아 체크섬을 확인한다(버전 · 체크섬은 스크립트에 고정).
  2. 그 Python에 `requirements.txt`(pytest 빼고)를 설치한다. 모든 패키지가 arm64 휠이어야 한다. 설치 뒤 `import` 확인을 한다
     (`studio.sh`가 확인하는 9개).
  3. 앱에 넣을 소스를 git이 추적하는 파일에서만 골라 복사한다(`catalogs/`, `build/`, `.env.local`, `user_motions/`, `sets/`, `output/` 같은 이 맥의 작업이
     들어가지 않게). `__pycache__`, 시험, 문서는 넣지 않는다.
  4. Electron 앱으로 묶고(electron-builder 등, 버전 고정), 안의 모든 실행 파일 · 라이브러리를 ad-hoc 서명한다(서명이 아예 없으면 Apple Silicon에서
     「손상됨」으로 열리지 않는다), `.dmg`를 만든다.
- 앱 버전 = `<날짜>-<git 짧은 해시>`. 작업 트리에 커밋하지 않은 변경이 있으면 빌드는 멈춘다(`--dirty`로만 허용, 버전에 `-dirty`).
- Node · Electron은 빌드 맥에만 필요하다. `app/`에 `package.json`과 잠금 파일을 두고, `node_modules`는 git에서 뺀다.
- 크기 추정(확인 안 됨): Python과 패키지 약 350MB + Electron 약 250MB → 앱 약 600MB, `.dmg` 약 250MB.

## 10. 시험 · 확인

- 지금 시험(`.venv/bin/python -m pytest tests/`)은 그대로 통과한다. 새 시험:
  - `AVATAR_DATA_DIR`를 주면 남는 탭의 쓰기가 모두 그 아래로 가고 `ROOT` 아래는 바뀌지 않는다(서버를 띄워 남는 탭의 주요 흐름: 카탈로그 불러오기,
    아이템 설정 저장, 모션 생성 한 번, 세트 저장, 내보내기, 설정 저장을 돌린 뒤 저장소 파일 목록 비교).
  - 앱 모드에서 빼는 탭이 화면에 없고 그 엔드포인트가 404다. 앱 모드가 아니면 모두 그대로다.
  - 「이 맥의 Claude Code」 찾기(PATH에 없을 때 흔한 위치에서 찾음, 없으면 안내).
  - 앱 모드에서 남는 탭의 흐름이 `node`를 실행하지 않는다(점검 단추 · 배지가 없고 `/api/checks`가 404).
  - 작업 내보내기: zip의 파일 목록과 `manifest.json`, API 키가 들어가지 않음, 휴지통 모션이 빠짐.
- 빌드 확인 스크립트: 만든 앱의 Python으로 `import` 확인, 그 Python으로 서버를 임시 데이터 폴더에서 띄워 `/viewer.html`과 `/api/catalogs`가 답하는지 본다.
- 사용자 확인(화면): 다른 맥(또는 새 사용자 계정)에 `.dmg`로 설치 → 처음 열기 안내 → 카탈로그 불러오기 → 아바타 모션 생성 → 아이템 저장 → 내보내기 →
  창 닫고 다시 열어 작업이 남았는지.

## 11. 문서

- 디자이너용 `docs/studio-app.md`: 설치, 처음 열기(그래도 열기), 데이터 위치, 새 버전 설치, 앱과 작업 지우기, 문제를 말할 때 알려 줄 것(앱 버전, 로그 위치).
- 개발자용: 같은 문서의 「만들기」 절 또는 `app/README.md`: 빌드 명령, 필요한 것(Node 버전), 버전 붙이는 법, 무엇이 앱에 들어가는지.
- `CLAUDE.md`에 한 줄: 앱 빌드 명령과, 저장소 뿌리에 쓰는 새 코드는 데이터 폴더를 거친다는 규칙.

## 12. 만드는 사람이 정해도 되는 것

- Electron 버전, electron-builder · electron-forge 중 무엇, `app/` 안의 구조, 빈 포트를 고르는 방법, 서버 준비를 기다리는 방법.
- 앱 아이콘(Figma 에셋을 바꾸지 않고 기존 그림에서 만든다), 「켜는 중」 · 「멈췄습니다」 화면의 모양.
- 앱에 넣을 소스의 정확한 목록(7절: 남는 탭이 쓰는 것은 반드시, 나머지는 빼도 됨).
- 앱의 최소 macOS 표시(`LSMinimumSystemVersion` 14.0)와 그보다 낮은 맥에서 보이는 문구.
