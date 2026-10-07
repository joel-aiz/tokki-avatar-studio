# 아바타 엔진 (시험판)

설계: `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md` · 계획: `docs/superpowers/plans/2026-10-03-engine-package-slice.md`

Rust + tiny-skia로 아이템별 묶음을 조립해 계산하고 그린다. 웹(wasm)·iOS·Android 예제 앱이 같은 코어를 쓴다.

## 만들기
묶음과 기준 그림은 커밋하지 않고 생성한다. 아래 어떤 항목이든 `engine/scripts/fixtures.sh`를 먼저 돌린다.

| 할 일 | 명령 |
|---|---|
| 묶음과 기준 | `engine/scripts/fixtures.sh` |
| 시험(맥) | `cd engine && cargo test` (속도는 `cargo test --release`) |
| 카탈로그 전체 묶음 | `.venv/bin/python pipeline/engine_bundle.py --all` → `build/engine_bundle` (약 1분 반). 고른 아이템만: `--items top/top003 hair/hair001 --out 폴더` |
| 전체 묶음 확인 | `cd engine && cargo test -p avatar-engine --release --test whole -- --ignored --nocapture` (모든 아이템을 읽고, 기본 아바타에 입혀 팔·다리를 움직여 그린다. 전체 묶음을 먼저 만든다) |
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh` → http://127.0.0.1:8790 |
| 웹 맥과 같은 그림 확인 | `node engine/web/test/parity.mjs` (`build-web.sh`가 만든 `pkg-node`와, `cd engine && cargo test`가 쓰는 `engine/fixtures/out/native/*.rgba` 필요. 시험을 먼저 돌린다) |
| iOS | `engine/scripts/build-ios.sh`, `cd engine/apple/Example && xcodegen generate` 후 Xcode로 실행 |
| iOS 시뮬레이터 빌드 | `xcodebuild -project AvatarExample.xcodeproj -scheme AvatarExample -destination 'platform=iOS Simulator,name=iPhone 15 Pro,OS=17.5' build` (`engine/apple/Example`에서) |
| Android | `engine/scripts/build-android.sh`, `cd engine/android && ./gradlew assembleDebug` (.aar는 아직 없고, .so와 바인딩이 예제 앱에 바로 들어간다) |

주의
- 처음 `build-web.sh`는 wasm-pack을 설치하느라 10분 넘게 걸린다.
- iOS 시뮬레이터는 `OS=17.5`를 적어야 이 맥에서 잡힌다.
- Android는 `JAVA_HOME`이 필요하다. Android Studio에 든 JDK를 쓴다: `export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"`. compileSdk는 34다.

## 잰 숫자 (545×763, 기본 조합)
| 항목 | 값 |
|---|---|
| 묶음 크기(시험 조합 다섯의 아이템, JSON) | 1.7 MB |
| 카탈로그 전체 묶음 | 아이템 376개(다른 아이템의 그림을 쓰는 것 20개 더), 15.8 MB, gzip 3.4 MB. 내보내기 92초. 아이템 하나 평균 40 KB, 가장 큰 것은 `bottom012` 879 KB |
| 아바타 하나에 필요한 것 | 공통 파일 셋(`catalog`·`shared`·`manifest`) 561 KB(gzip 68 KB) + 기본 조합의 아이템 410 KB(gzip 65 KB) |
| 전체 묶음 읽기(맥 release) | 파일 읽기 30 ms, 해석 51 ms. 조립은 아바타 하나 약 0.6 ms |
| 모든 아이템 그리기 | 396개(그림을 나눠 쓰는 것 포함)를 기본 아바타에 입혀 팔·다리를 끝까지 움직여도 빠진 것·멈춤 없음. 한 장 평균 1.1 ms(맥 release) |
| 기준 그림과의 차이(가장 큰 것) | 0.126% 픽셀 (gloves, fold_left). 기준은 0.3% |
| 웹(wasm)과 맥의 그림 차이 | 0 (같음) |
| 맥 release 프레임당 | 약 1.0 ms |
| iOS 시뮬레이터 프레임당 | `renderInto` 약 0.7 ms, 복사해서 받는 `render` 약 3.7 ms (iPhone 15 Pro, iOS 17.5 시뮬레이터, 60장 평균) |
| wasm 크기 | 764 KB (`engine/web/pkg/avatar_web_bg.wasm`) |
| Android `libavatar_ffi.so` | arm64 1.7 MB (APK 안 압축 1.16 MB), armv7 1.4 MB, x86_64 2.0 MB. 디버그 APK 5.9 MB |
| 아이폰 프레임당 | 약 2.2 ms (iPhone 14 Pro, 예제 앱의 「계산·그리기」, `renderInto`). 60 fps 한 프레임 16.7 ms의 약 13% |
| Android 에뮬레이터 프레임당 | 약 1.0 ms (Pixel 8 API 34 에뮬레이터, arm64, 이 맥의 CPU로 돈다. 계산 + `renderInto` + Bitmap 복사). `adb logcat -s avatar`에 1초 평균이 찍힌다 |
| Android 기기 / 브라우저 | 예제 앱에서 사용자가 잰다 |

## 아직 안 하는 것
연기 엔진, 모델, 몸짓·기호·효과·하트, 두 아바타(나·상대) 표시, 내려받기·캐시, 배포. 지금은 한 아바타를 묶음에서 조립해 그리는 데까지다.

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
- 캔버스는 4096×4096 픽셀(RGBA 약 64 MB)까지만 그린다. 넘으면 그리지 않는다(`render`는 빈 결과, `renderInto`는 `false`).
