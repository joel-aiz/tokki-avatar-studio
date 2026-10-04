# 아바타 엔진 (시험판)

설계: `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md` · 계획: `docs/superpowers/plans/2026-10-03-engine-package-slice.md`

Rust + tiny-skia로 아이템별 묶음을 조립해 계산하고 그린다. 웹(wasm)·iOS·Android 예제 앱이 같은 코어를 쓴다.

## 만들기
묶음과 기준 그림은 커밋하지 않고 생성한다. 아래 어떤 항목이든 `engine/scripts/fixtures.sh`를 먼저 돌린다.

| 할 일 | 명령 |
|---|---|
| 묶음과 기준 | `engine/scripts/fixtures.sh` |
| 시험(맥) | `cd engine && cargo test` (속도는 `cargo test --release`) |
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh` → http://127.0.0.1:8790 |
| 웹 맥과 같은 그림 확인 | `node engine/web/test/parity.mjs` (`build-web.sh`가 만든 `pkg-node` 필요) |
| iOS | `engine/scripts/build-ios.sh`, `cd engine/apple/Example && xcodegen generate` 후 Xcode로 실행 |
| iOS 시뮬레이터 빌드 | `xcodebuild -project AvatarExample.xcodeproj -scheme AvatarExample -destination 'platform=iOS Simulator,name=iPhone 15 Pro,OS=17.5' build` (`engine/apple/Example`에서) |
| Android | `engine/scripts/build-android.sh`, `cd engine/android && ./gradlew assembleDebug` |

주의
- 처음 `build-web.sh`는 wasm-pack을 설치하느라 10분 넘게 걸린다.
- iOS 시뮬레이터는 `OS=17.5`를 적어야 이 맥에서 잡힌다.
- Android는 `JAVA_HOME`이 필요하다. Android Studio에 든 JDK를 쓴다: `export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"`. compileSdk는 34.

## 잰 숫자 (545×763, 기본 조합)
| 항목 | 값 |
|---|---|
| 묶음 크기(시험 조합 다섯의 아이템, JSON) | 1.7 MB |
| 기준 그림과의 차이(가장 큰 것) | 0.126% 픽셀 (gloves, fold_left). 기준은 0.3% |
| 웹(wasm)과 맥의 그림 차이 | 0 (같음) |
| 맥 release 프레임당 | 약 1.0 ms |
| iOS 시뮬레이터 프레임당 | 약 4 ms (iPhone 15 Pro, iOS 17.5 시뮬레이터) |
| wasm 크기 | 764 KB (`engine/web/pkg/avatar_web_bg.wasm`) |
| Android `libavatar_ffi.so` | arm64 1.7 MB (APK 안 압축 1.16 MB), armv7 1.4 MB, x86_64 2.0 MB. 디버그 APK 5.9 MB |
| 아이폰 / Android 기기 / 브라우저 | 예제 앱에서 사용자가 잰다 |

## 아직 안 하는 것
연기 엔진, 모델, 몸짓·기호·효과·하트, 두 아바타(나·상대) 표시, 내려받기·캐시, 배포. 지금은 한 아바타를 묶음에서 조립해 그리는 데까지다.

## 설계와 다른 API
팔은 팔꿈치만 받는다: `setArm(side, fore)`. 어깨는 고정이라 위팔 각도는 받지 않는다.
