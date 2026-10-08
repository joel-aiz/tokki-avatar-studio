# 아바타 엔진 (시험판)

설계: `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md` · 계획: `docs/superpowers/plans/2026-10-03-engine-package-slice.md` · 연기 재생 설계: `docs/superpowers/specs/2026-10-07-engine-acting-player-design.md`

Rust + tiny-skia로 아이템별 묶음을 조립해 계산하고 그린다. 파이썬이 만든 연기 계획을 시각에 맞춰 재생한다. 웹(wasm)·iOS·Android 예제 앱이 같은 코어를 쓴다.

## 만들기
묶음과 기준 그림은 커밋하지 않고 생성한다. 무엇을 하든 `engine/scripts/fixtures.sh`를 먼저 돌린다.

| 할 일 | 명령 |
|---|---|
| 묶음과 기준 | `engine/scripts/fixtures.sh` |
| 시험(맥) | `cd engine && cargo test` (속도는 `cargo test --release`) |
| 카탈로그 전체 묶음 | `.venv/bin/python pipeline/engine_bundle.py --all` → `build/engine_bundle` (약 1분 30초). 고른 아이템만: `--items top/top003 hair/hair001 --out 폴더` |
| 전체 묶음 확인 | `cd engine && cargo test -p avatar-engine --release --test whole -- --ignored --nocapture` (모든 아이템을 읽고, 기본 아바타에 입혀 팔·다리를 움직여 그린다. 전체 묶음을 먼저 만든다) |
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh` → http://127.0.0.1:8790 (묶음 `bundle`과 샘플 대화 `performances`를 함께 내준다) |
| 웹 맥과 같은 그림 확인 | `node engine/web/test/parity.mjs` (`build-web.sh`가 만든 `pkg-node`와, `cd engine && cargo test`가 쓰는 `engine/fixtures/out/native/*.rgba` 필요. 시험을 먼저 돌린다) |
| iOS | `engine/scripts/build-ios.sh`, `cd engine/apple/Example && xcodegen generate` 후 Xcode로 실행 (`project.yml`이 바뀌었으니 `xcodegen generate`를 다시 돌린다) |
| iOS 시뮬레이터 빌드 | `xcodebuild -project AvatarExample.xcodeproj -scheme AvatarExample -destination 'platform=iOS Simulator,name=iPhone 15 Pro,OS=17.5' build` (`engine/apple/Example`에서) |
| Android | `engine/scripts/build-android.sh`, `cd engine/android && ./gradlew assembleDebug` (.aar는 아직 없고, .so와 바인딩이 예제 앱에 바로 들어간다. `build-android.sh`가 묶음과 `performances`를 앱 assets로 복사한다) |

주의
- 처음 `build-web.sh`는 wasm-pack을 설치하느라 10분 넘게 걸린다.
- iOS 시뮬레이터는 `OS=17.5`를 적어야 이 맥에서 잡힌다.
- Android는 `JAVA_HOME`이 필요하다. Android Studio에 든 JDK를 쓴다: `export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"`. compileSdk는 34다.

## 연기 재생
연기 계획은 파이썬 파이프라인이 만들고(대본 하나, 아바타 하나에 JSON 하나), 엔진은 앱이 주는 시각의 순간을 그린다. 엔진에는 타이머가 없다. 시계는 앱이 가진다. 같은 시각을 두 엔진에 주면 두 아바타가 맞물리고, 일시정지·되감기는 앱이 넣는 시각만 바꾸면 된다.

| | Swift / Kotlin | 웹(wasm) |
|---|---|---|
| 계획 읽기 | `Performance(json:)` (깨졌거나 형식 버전이 다르면 오류) | `new Performance(bytes)` |
| 전체 길이(초) | `duration()` | `.duration` |
| 대사 목록 | `lines()` → `SpokenLine`(`number`, `mine`, `text`, `start`, `end`) | `linesJson()` (JSON 문자열) |
| 그 시각에 말하는 대사 | `said(seconds:)` → `Said`(`line`: `lines()`의 번호, `chars`: 말한 글자 수), 없으면 nil | `saidLine(seconds)` (없으면 -1), `saidChars(seconds)` |
| 재생 시작 | `engine.play(performance:)` (던진다) | `engine.play(performance)` |
| 지금 몇 초인지 | `engine.seek(seconds:)` | `engine.seek(seconds)` |
| 재생 끝 | `engine.stop()` | `engine.stop()` |
| 재생 중인지 | `engine.playing()` | `engine.playing()` |

`play`는 처음 시각에서 시작하고, `seek` 뒤 `renderInto`(웹은 `render`)로 그 순간을 그린다.

웹에서 이 클래스는 `Performance`라는 이름으로 내보내진다. 브라우저의 전역 `performance` 객체(시간 재는 `performance.now()`)와 이름이 겹치니 가져올 때 다른 이름으로 바꾼다. 예제는 `Plan`을 쓴다: `import init, { Performance as Plan } from './pkg/avatar_web.js'`.

- 0보다 작은 시각은 0, 끝을 넘으면 마지막 프레임으로 본다. 숫자가 아닌 값은 0이다.
- 재생 중 `setLook`·`setChannel`·`setFeeling`의 값은 계획의 값에 더해진다. 감정 다이얼은 얼굴의 모든 부위에 더해진다. 다이얼 값은 앱이 `tick(dt)`나 `snap()`을 부를 때만 따라온다(값을 넣는 것만으로는 그림이 바뀌지 않는다). `setArm`·`setLeg`는 무시한다(몸짓 클립과 겹치면 팔이 튄다).
- `play`는 계획이 쓰는 몸짓·기호·효과·채널·감정이 묶음에 없으면 오류를 낸다. 이때 엔진은 재생하던 것을 그대로 둔다.
- 길이가 1시간(3,600초)을 넘거나 시각이 -3,600~7,200초 밖에 있는 계획은 읽을 때 거절한다.
- 재생하지 않을 때는 이전과 같다. 넣은 값을 따라가며 그린다(`tick`).

### 대사의 말하는 사람
계획의 `lines`에서 `mine`은 그 계획이 속한 아바타가 한 대사면 참, 그 대화 상대가 한 대사면 거짓이다(`number`는 계획 안의 순서). 한 대화의 두 계획(나·상대)에는 같은 대사가 들어 있다. 예제는 나의 계획의 대사를 보여 주고 `mine`이 참이면 「나」로 적는다. 라이브 대화(`Chat`)의 `lines()`에서는 `mine`이 「내가 한 말」이고 `number`는 대화 전체에서 이어지는 번호다. 말한 글자 수는 코드 포인트로 센다(파이썬이 글자를 세는 방식과 같다).

## 규칙이 앱에 들어가는 방법
- **로직은 Rust 코드**로 엔진에 컴파일된다: 얼굴 규칙(`face.rs`), 곡선(`curves.rs`), 계획 읽기(`performance.rs`), 몸·클립(`body.rs`).
- **값은 묶음의 `shared.json`** 에 들어 있다. `face`에는 감정 표정과 상수, `acting`에는 몸짓·기호·효과 클립(30 fps), 몸의 상수, 모션 타입별로 빼는 뼈, 관절 범위가 있다.
- 파이썬에서 값만 고치면 다시 내보내기만 하면 된다. 로직을 고치면 Rust도 같이 고쳐야 한다.

파이썬의 연기 규칙을 고친 뒤 절차:
1. `engine/scripts/fixtures.sh`로 묶음과 기준을 다시 만든다.
2. `cd engine && cargo test`를 돌린다.
3. 값 비교 시험이 어긋난 샘플·프레임·부분을 알려 준다. 그 자리를 Rust에서 고친다. 허용 오차를 늘려서 통과시키지 않는다.

### 묶음 형식 버전 2
채널 반응표(`tables.keys`)가 `shared.json`에서 빠졌다. 엔진은 형식 버전 1 묶음을 받으면 오류를 낸다. 연기 계획 자체의 형식 버전은 1이다(묶음과 따로다).

### 묶음 형식 버전 3
`shared.json`에 연기 규칙의 데이터(`rules`)가 들어간다. 엔진은 `rules`가 없거나 깨졌거나 이름이 얼굴·연기 데이터에 없으면 형식 오류를 내고, 형식 버전 2 묶음은 받지 않는다. 한 묶음에서 만든 엔진들은 묶음의 공통 데이터(`Arc<Shared>`)를 복사하지 않고 나눠 쓴다.

## 시험
파이썬과 값을 비교하는 것이 중심이다. 값이 같으면 그림은 기존 그리기 코드가 맡는다.

| 무엇 | 비교한 양 | 가장 큰 차이 |
|---|---|---|
| 얼굴 규칙 | 채널 조합 400개 | 소수 셋째 자리까지 같음 |
| 곡선 | 26개 트랙, 8,126개 점 | 5e-10 |
| 계획 → 채널 값 | 5,060프레임, 429,094개 값 | 5e-7 (기준 값의 반올림) |
| 계획 → 리그 제어값 | 14,076프레임, 파일 38개, 모션 타입 여섯 모두(human 5,060, suit 2,414, tub 2,414, animal 1,396, cat 1,396, legfix 1,396) | 소수 셋째 자리까지 같음 |
| 그림 | 고른 순간 63개 | 가장 나쁜 것이 0.127% 픽셀 (기준 0.3%) |
| 웹(wasm)과 맥 | 자세 14개 + 연기 순간 63개 | 0 (같음) |

시험 샘플은 예제의 여섯에 「프레임 경계」(`boundary`)가 하나 더 있다. 시험에만 쓰고 예제 앱의 목록에는 없다. 몸짓 마크 하나가 1.1500000000000001초(34.5프레임)에서 시작해서, 계획의 숫자를 한 자리라도 틀리게 읽으면 클립이 한 프레임 일찍 시작한다. 그래서 엔진은 숫자를 정확히 읽는다(`serde_json`의 `float_roundtrip`).

## 예제
세 앱 모두 두 아바타(왼쪽 상대, 오른쪽 나)가 샘플 대화 여섯 개를 연기한다: 인사, 축하와 신남, 걱정과 위로, 장난, 짧은 반응이 연달아, 효과(하트 눈·눈물·침). 샘플 선택, 재생/일시정지, 다시, 시간 슬라이더, 지금 말하는 대사가 있다. 효과 샘플은 `catalog/chat_samples.json`에 효과를 켜는 대화가 없어서 `pipeline/engine_bundle.py`에서 따로 만든다.

- 웹: `engine/scripts/serve-web.sh`가 `bundle`과 `performances`를 내준다.
- iOS: `project.yml`이 바뀌었으니 `xcodegen generate`를 다시 돌린다. 프레임 시간은 Xcode 콘솔에 `frame ms … (two avatars)`로 찍힌다.
- Android: `build-android.sh`가 `performances`를 assets로 복사한다. 프레임 시간은 `adb logcat -s avatar`.

## 잰 숫자 (545×763, 기본 조합)
| 항목 | 값 |
|---|---|
| 묶음 크기(시험 조합 다섯의 아이템과 공통 파일, JSON) | 2.3 MB (아이템 1.2 MB, `shared.json` 969 KB, `catalog.json` 170 KB) |
| 카탈로그 전체 묶음 | 아이템 376개(다른 아이템의 그림을 쓰는 것 20개 더), 16.4 MB, gzip 3.5 MB. 내보내기 90초. 아이템 하나 평균 40 KB, 가장 큰 것은 `bottom012` 879 KB |
| `shared.json` | 반응표가 있던 형식 1: 346 KB(gzip 39 KB) → 반응표를 뺀 뒤 14 KB(gzip 3 KB) → 연기 클립을 더한 뒤 969 KB(gzip 139 KB). 몸짓 클립은 모션 타입 여섯에서 내용이 같으면 한 번만 담는다(몸짓 28종) |
| 아바타 하나에 필요한 것(연기 이전) | 공통 파일 셋(`catalog`·`shared`·`manifest`) 561 KB(gzip 68 KB) + 기본 조합의 아이템 410 KB(gzip 65 KB). 연기를 더한 뒤 `shared.json`이 커진 만큼 공통 파일이 늘었다 |
| 연기 계획 | 인사 대화(13초) 아바타 한 명분 약 16.5 KB. 샘플 여섯의 계획 열두 개를 모두 합쳐 187 KB |
| 전체 묶음 읽기(맥 release) | 파일 읽기 30 ms, 해석 51 ms. 조립은 아바타 하나 약 0.6 ms |
| 모든 아이템 그리기 | 396개(그림을 나눠 쓰는 것 포함)를 기본 아바타에 입혀 팔·다리를 끝까지 움직여도 빠진 것·멈춤 없음. 한 장 평균 1.1 ms(맥 release) |
| 기준 그림과의 차이(가장 큰 것) | 0.126% 픽셀 (gloves, fold_left). 기준은 0.3% |
| 웹(wasm)과 맥의 그림 차이 | 0 (같음) |
| 맥 release 프레임당 | 약 1.0 ms (연기 이전, 연기 없이 그리기만) |
| 맥 release 연기 프레임당 | 약 0.65 ms (`seek` + `render` 545×763, 인사 대화 나의 계획, 기본 조합, 600장 평균) |
| iOS 시뮬레이터 프레임당 | `renderInto` 약 0.7 ms, 복사해서 받는 `render` 약 3.7 ms (iPhone 15 Pro, iOS 17.5 시뮬레이터, 60장 평균) |
| wasm 크기 | 1.2 MB(1,238,965바이트), gzip 447 KB (`engine/web/pkg/avatar_web_bg.wasm`). 연기 이전은 764 KB |
| Android `libavatar_ffi.so` | arm64 1.7 MB (APK 안 압축 1.16 MB), armv7 1.4 MB, x86_64 2.0 MB. 디버그 APK 5.9 MB |
| 아이폰 프레임당(연기 이전) | 약 2.2 ms (iPhone 14 Pro, 연기 재생 전의 한 아바타 예제 앱 「계산·그리기」, `renderInto`). 60 fps 한 프레임 16.7 ms의 약 13% |
| 연기 프레임당(`seek` + 그리기, 545×763) | iOS 시뮬레이터 아바타 하나 2.1 ms(Swift 시험). 예제 앱 두 아바타 약 2.0~2.4 ms(iPhone 15 Pro 시뮬레이터, iOS 17.5). Android 에뮬레이터 두 아바타 약 3 ms, Bitmap 복사 두 번 포함(Pixel 8 API 34, 이 맥). 웹 Node 두 아바타 4.0 ms(캔버스 올리기 제외) |
| Android 에뮬레이터 프레임당(연기 이전) | 약 1.0 ms (Pixel 8 API 34 에뮬레이터, arm64, 이 맥의 CPU로 돈다. 계산 + `renderInto` + Bitmap 복사). `adb logcat -s avatar`에 1초 평균이 찍힌다 |
| 실기기(연기 재생), Android 기기, 브라우저 | 예제 앱에서 사용자가 잰다 |

## 아직 안 하는 것
- 대사에서 연기 계획 만들기. 다음 단계다. `pipeline/acting.py`의 `perform`(함수 하나가 약 620줄)을 Rust로 옮긴다. 지금 엔진은 파이썬이 만든 계획을 재생만 한다.
- 모델 실행, 글자가 들어오는 대로 연기하기(스트리밍), 목소리에 입 맞추기.
- 액세서리의 보조 모션(꼬리, 모자 장식).
- 내려받기·캐시, 배포.

## 설계와 다른 API
팔은 팔꿈치만 받는다: `setArm(side, fore)`. 어깨는 고정이라 위팔 각도는 받지 않는다.

웹(wasm)은 모바일과 모양이 다르다.
- 묶음 클래스 이름이 `Bundle`이다(모바일은 `AvatarBundle`).
- 조합(selection)을 맵이 아니라 JSON 문자열로 받는다.
- 팔은 `setArm(left: boolean, fore)`로 쪽을 불리언으로 고른다(모바일은 `setArm(side, fore)`).
- `missing()`은 속성이 아니라 메서드다(모바일·웹 모두 `missing()` 호출).

묶음에 파일이 없는 아이템은 묶음을 실패시키지 않는다. 엔진이 나머지를 그리고 그 아이템을 `missing()`에 올린다. 앱이 아이템을 하나씩 내려받는 쓰임을 위한 것이다. 형식이 깨진 묶음(JSON 오류, 표 길이 불일치, 관절·`slots` 누락, 뼈 부모 순환)은 패닉이 아니라 `EngineError::Format`으로 돌려준다.

## 모바일에서 프레임 받기
매 프레임 그릴 때는 `renderInto(address, length, width, height)`를 쓴다. 앱이 한 번 잡아 둔 메모리에 엔진이 바로 그린다. 복사가 없고 프레임마다 새로 잡는 메모리도 없다.

- `address`는 버퍼의 주소, `length`는 바이트 수로 `width × height × 4`와 같아야 한다. RGBA, 불투명.
- 주소가 0이거나, 길이가 크기와 맞지 않거나, 크기가 0 또는 한계를 넘으면 `false`를 돌려주고 메모리를 건드리지 않는다.
- **메모리는 앱이 책임진다.** `length` 바이트를 쓸 수 있어야 하고, 호출이 끝날 때까지 살아 있어야 하며, 그동안 다른 곳에서 쓰면 안 된다. 엔진은 이를 확인할 수 없다. 주소가 틀리면 앱의 메모리가 깨진다.
- iOS 예제: `UnsafeMutableRawPointer`로 한 번 잡고, 그 메모리 위의 `CGContext`에서 `makeImage()`로 화면에 올린다.
- Android 예제: `ByteBuffer.allocateDirect`로 한 번 잡고 주소는 JNA의 `Native.getDirectBufferPointer`로 얻는다. 그린 뒤 `Bitmap.copyPixelsFromBuffer`로 한 번 복사한다. Bitmap 메모리에 바로 그리려면 NDK의 JNI 코드가 따로 필요해서 이 복사는 남겼다.

`render(width, height)`는 그대로 있다. 프레임을 `Data` / `ByteArray`로 복사해서 돌려주므로(엔진 버퍼 → `Vec` → UniFFI `RustBuffer` → `Data` / `ByteArray`, 프레임당 약 1.6 MB) 한 장만 뽑을 때 쓴다. 매 프레임 부르면 Android 60 fps에서 초당 약 100 MB가 쓰레기로 쌓인다.

## 알려진 한계
- 든 아이템: 엔진은 쉬는 자세에서는 든 아이템을 보이고, 손 몸짓 동안에는 숨긴다(프로젝트의 규칙). 스튜디오가 구운 연기 모션은 계획에 손 몸짓이 하나라도 있으면 대화 내내 그 아이템을 숨긴다(값이 없는 프레임을 0으로 채우기 때문이다). 엔진은 이를 따르지 않는다.
- 효과의 모양은 정확한 시각에 바뀌고, 투명도만 30 fps 프레임 사이를 잇는다.
- `shared.json`이 클립 때문에 커졌다: 14 KB에서 969 KB(gzip 139 KB)가 됐다. 앱은 처음 한 번 받는다.
- 계획의 값에는 한계가 있다. 키·펄스 값과 숨쉬기 진폭은 절댓값 1e6 이하, 몸짓 `size`는 0~4, 키는 20만 개, 클립(몸짓·마크·효과)과 대사는 각 1만 개까지다. 넘으면 읽을 때 거절한다.
- 캔버스는 4096×4096 픽셀(RGBA 약 64 MB)까지만 그린다. 넘으면 그리지 않는다(`render`는 빈 결과, `renderInto`는 `false`).
