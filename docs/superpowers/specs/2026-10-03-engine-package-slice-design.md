# 엔진 패키지 시험판 설계

날짜: 2026-10-03 · 브랜치: `worktree-engine-package`

## 목표

리그 엔진, 연기 엔진, 연기 모델 실행을 iOS·Android·웹에서 쓰는 패키지로 만든다. 전체를 한 번에 만들지 않고, 먼저
**데이터 내보내기 → 조립·계산 → 그리기**를 얇게 관통하는 시험판을 만든다. 시험판은 아바타 하나를 세 플랫폼에서 그리고 표정·시선·팔을
움직여, Rust 엔진을 세 플랫폼에 붙이는 방식과 데이터 형식, 엔진 인터페이스의 뼈대를 확인한다.

## 정한 것

| 항목 | 결정 | 이유 |
|---|---|---|
| 언어 | Rust | 계산 코드를 한 번만 쓰고, Swift·Kotlin·TypeScript 연결 코드를 자동으로 만든다(UniFFI, wasm-bindgen) |
| 그리기 | 패키지가 직접 그린다 | 스트리밍 중 연기, 듣는 쪽 반응, 두 아바타 같은 시간표 같은 실시간 동작이 전제다. Lottie를 만들어 재생하면 메시지마다 끊긴다 |
| 그리기 라이브러리 | tiny-skia(순수 Rust, CPU) | 지금 시제품이 쓰는 그리기는 채우기(nonzero/evenodd), 선(두께·끝·꺾임), 투명도뿐이다. C++ 교차 빌드가 없어 시험판의 가장 큰 위험이 사라진다. 모자라면 그리기만 ThorVG·GPU로 바꾼다 |
| 아바타 데이터 | 아이템별 데이터를 받아 기기에서 조립 | 옷을 바꿀 때 서버 요청이 없다. 서버는 정적 파일만 둔다 |
| 연기 모델 | iOS·Android는 기기 안(llama.cpp), 웹은 서버 판정 | 웹에서 1.3GB 모델을 받는 것은 현실적이지 않다. 엔진은 판정 결과를 받는 입구만 둔다 |
| 저장소 | 이 저장소 안 `engine/` | 데이터 형식이 바뀔 때 내보내기와 엔진을 한 커밋에서 맞춘다 |

## 전체 작업의 나눔

| # | 하위 작업 | 내용 | 기대는 것 |
|---|---|---|---|
| 1 | 데이터 내보내기(파이썬) | 아이템별 리그 조각, 공통 표, 카탈로그 규칙을 엔진이 읽는 파일로 | 없음 |
| 2 | 조립 + 계산(Rust) | 아이템을 쌓고 매 프레임 뼈·변형·스킨을 계산해 경로를 냄 | 1 |
| 3 | 그리기 + 플랫폼 화면 | tiny-skia로 그리고 iOS·Android·웹 화면에 올림 | 2 |
| 4 | 연기 엔진(Rust) | `pipeline/acting.py`를 옮김. 파이썬과 같은 결과인지 비교 | 1 |
| 5 | 모델 실행 | 문장 나누기, 입력 형식, 출력 문법·해석. 모바일은 llama.cpp, 웹은 판정 결과 입구 | 4 |
| 6 | SDK와 예제 앱 | Swift·Kotlin·TypeScript 인터페이스, 배포 | 2~5 |

**이 문서의 범위는 1·2·3의 시험판이다.** 4~6은 시험판 결과를 보고 각각 설계한다.

## 1. 구조

```
[이 저장소: 파이썬]                       [엔진 패키지: Rust]                       [앱]
 catalog/assets (그림 452개)
   └ 내보내기 도구 ──▶ 데이터 묶음 ──(정적 파일)──▶ 조립 ─▶ 계산 ─▶ 그리기 ──▶ 화면
                                                          ▲
                                         표정·시선·팔 값 ──┘
```

| 단위 | 하는 일 | 입력 → 출력 |
|---|---|---|
| 내보내기(파이썬) | 아이템별 리그 조각과 공통 표를 파일로 씀 | 그림·파이프라인 → 데이터 묶음 |
| 조립(Rust) | 고른 아이템으로 보일 부품, 색, 쌓는 순서를 정함 | 조합 + 묶음 → 장면 |
| 계산(Rust) | 매 프레임 뼈·변형·스킨을 계산해 경로를 냄(`catalog/rig_engine.js`를 옮김) | 장면 + 자세 값 → 경로 목록 |
| 그리기(Rust, tiny-skia) | 경로 목록을 픽셀 버퍼에 칠함 | 경로 목록 → RGBA 버퍼 |
| 플랫폼 껍데기 | 버퍼를 화면에 올리고 조작을 전달 | iOS(Swift), Android(Kotlin), 웹(TypeScript) |

- 계산과 그리기 사이는 "이번 프레임의 경로 목록" 하나로만 잇는다. 그리기를 바꿔도 계산은 그대로다.
- 엔진은 파이프라인의 표정 규칙 코드를 모른다. 채널 반응표(값마다 뼈·모양·투명도·색이 얼마나 바뀌는지)를 보간해 더한다
  (뼈 이동·회전은 더하고, 크기는 곱하고, 투명도는 쉬는 값에서 가장 먼 것, 색 변화는 더함). 지금 시제품과 같다.
- 엔진이 직접 하는 규칙은 시제품과 같다: 시선 따라 머리, 팔 뼈 회전, 팔을 몸 앞으로 접을 때 앞 팔 사본·윤곽선·가장자리, 팔이 움직이면
  든 아이템 흐리기, 피부색 변화, 관절 범위(`joint_rules.options()`), 치마 밑 다리 한계.

## 2. 데이터 묶음 형식

```
bundle/
  manifest.json                  형식 버전(formatVersion), 아이템 목록, 파일 이름, 해시, 같은 리그를 쓰는 아이템의 연결
  catalog.json                   슬롯, 기본 아이템, 보이기·숨기기 규칙과 태그, 층(layerBands), 팔레트와 색 연결, 배경, 모션 타입 표
  shared.json                    채널 반응표(rig_package.channel_tables), 기호·효과 모양, 관절 규칙, 캔버스 크기,
                                 든 아이템·앞 팔 사본 트랙 이름, 감사 팔 자세
  items/<슬롯>/<아이템>.json      아이템 하나의 리그 조각
```

아이템 파일:

| 항목 | 내용 |
|---|---|
| bones | 이름, 기준점, 부모 |
| layers | 이름, 뼈, 위치(x, y), 층 번호(band), 순서(order), 보이기 키(layerKey), 기본 투명도, 투명도 고정 여부, 별칭 |
| paths | 절대 베지어 점 `[vx, vy, ix, iy, ox, oy]`, 닫힘, 채우기·선·투명도·채우기 규칙·끝 모양·꺾임 모양, 색 ID(colorId), 피부색 역할(role) |
| morph | 기본 모양과 목표 모양들. 다른 부품의 가중치를 따르는 것(follow) |
| skin | 나눈 제어점(장면 좌표), 점마다 뼈 가중치, 기준 뼈 |
| legLimits | 치마·코트 밑 다리 범위 |
| 얼굴만 | 피부색 역할의 색, 오른팔 관절 위치와 하트 거리 |

- 팔레트 색은 아이템 파일에 굽지 않는다. 경로마다 색 ID를 두고 조립할 때 칠한다(지금 `rig_package.build`와 같다).
- 모든 아이템을 리그(`catalog_rig.item_rig`)에서 내보낸다. 스튜디오가 안 움직이는 아이템을 저장된 Lottie 조각에서 가져오는 갈래는 쓰지 않는다.
- 같은 리그를 쓰는 아이템(`catalog_rig.shared_rigs`: 얼굴의 색 변형)은 manifest에서 한 파일을 가리킨다.
- 보이기 규칙은 `catalog.json`을 그대로 읽고, `pipeline/catalog_model.py`(171줄)의 `layers`, `selected_items`, `colors`, `background`를 Rust로 옮긴다.
- 인코딩은 JSON. 크기가 문제면 다음 단계에서 이진 형식으로 바꾸되 구조는 유지한다.
- 좌표는 장면 좌표(캔버스 기준). 모든 아이템이 기준 머리 위치(`catalog_rig.reference_head_box`)로 리깅되므로 바로 맞물린다.
- 내보내기 도구는 `pipeline/engine_bundle.py`. `--items`로 아이템을 고르거나 전체를 내보낸다. 시험판은 시험판 아바타와 시험 조합의 아이템만.

## 3. 엔진 인터페이스

```swift
let bundle = try AvatarBundle(files: files)               // 파일 이름 → 바이트
let avatar = try AvatarEngine(bundle: bundle, selection: ["faceexpression": "faceexpression001-01",
                                                          "hair": "hair001", "top": "top003", "bottom": "bottom001"])
avatar.setFeeling("joy", 0.8)
avatar.setChannel("gaze_x", 0.5)
avatar.setLook(x: 0.3, y: -0.1, head: 1.0)
avatar.setArm(.right, upper: 0, fore: 40)                 // 도
avatar.setLeg(.left, thigh: 0, shin: 0)
avatar.tick(dt: 1.0 / 60)
let frame = avatar.render(width: 512, height: 720)        // RGBA, 엔진이 들고 있는 버퍼
avatar.missing                                            // 묶음에 없어 빠진 아이템
```

- 엔진은 네트워크·파일을 모른다. 내려받기·캐시·버전 관리는 앱이 한다.
- 그리는 시점은 앱이 정한다(iOS CADisplayLink, Android Choreographer, 웹 requestAnimationFrame). 엔진에 타이머·스레드가 없다.
- `set…`은 목표 자세를 바꾸고, `tick`마다 따라간다(시제품의 `follow` 0.06초).
- 픽셀 버퍼는 엔진이 하나를 들고 다시 쓴다. 웹은 WASM 메모리를 캔버스로 복사한다.
- 모르는 채널·감정 이름, 모르는 형식 버전은 오류. 없는 아이템만 예외로 나머지로 그리고 `missing`에 남긴다.
- Swift·Kotlin은 UniFFI, TypeScript는 wasm-bindgen으로 자동 생성한다.

## 4. 폴더와 빌드

```
engine/
  rust-toolchain.toml
  core/      묶음 읽기, 조립, 계산, 그리기. 플랫폼 코드 없음. cargo test로 맥에서 시험
  ffi/       UniFFI(Swift·Kotlin)와 wasm-bindgen(웹) 연결
  apple/     iOS 예제(SwiftUI)
  android/   Android 예제(Kotlin)
  web/       웹 예제(TypeScript + canvas)
  fixtures/  파이썬이 만든 시험 기준
  scripts/   build-ios.sh, build-android.sh, build-web.sh
```

| 플랫폼 | 결과물 | 대상 |
|---|---|---|
| iOS | `.xcframework` + Swift | 기기 arm64, 시뮬레이터 arm64 |
| Android | `.so` + Kotlin → `.aar` | arm64-v8a, armeabi-v7a, x86_64 |
| 웹 | `.wasm` + TypeScript | 브라우저 |

- 이 맥에 필요한 설치: Rust 최신 안정판과 대상(`aarch64-apple-ios`, `aarch64-apple-ios-sim`, Android 셋, `wasm32-unknown-unknown`),
  `cargo-ndk`, `wasm-pack`, `ANDROID_HOME`·NDK 경로. 버전은 `rust-toolchain.toml`에 적는다.
- 예제 화면(세 플랫폼 같음): 아바타 하나, 슬라이더(기쁨, 시선 좌우, 오른팔 접기), 프레임당 계산·그리기 시간(ms).

## 5. 시험

**파이썬이 만드는 기준**(`engine/fixtures/`, 내보내기 도구가 함께 씀):
- 조합 여러 개의 보일 부품과 쌓는 순서: 시험판 아바타, 치마(다리 한계), 모자(머리 가림), 안경(얼굴 아이템), 얼굴 색 변형(같은 리그)
- 자세별 기준 그림(PNG, 파이프라인이 그린 것): 쉬는 얼굴, 기쁨 0.8, 시선 옆, 오른팔 접기
- 채널 몇 개의 뼈·모양 값

**Rust 시험**(`cargo test`):

| 시험 | 통과 기준 |
|---|---|
| 묶음 읽기: 형식 버전 오류, 없는 아이템 | 정확히 일치 |
| 조립: 보일 부품, 쌓는 순서 | 파이썬과 정확히 일치 |
| 채널 계산: 뼈 이동·회전·크기, 모양 가중치 | 소수 셋째 자리까지 |
| 그림: 같은 자세의 기준 그림과 차이 나는 픽셀 비율 | 첫 결과를 보고 정해 고정. 실패하면 차이 그림을 남김 |

그림은 완전히 같을 수 없다. 파이썬은 Lottie로 구워 다른 라이브러리로 그리고, 엔진은 tiny-skia로 그린다. 팔을 크게 접을 때 스킨 계산이
몇 px 다를 수 있다(`docs/face-acting.md` 엔진 시제품).

**플랫폼**: 웹은 Node에서 `render` 결과가 맥 Rust와 같은지 시험한다. iOS 시뮬레이터, Android 에뮬레이터 실행까지 확인한다.
실제 기기 속도는 사용자가 잰다.

## 끝났다고 보는 기준

1. 시험판 아바타가 세 플랫폼에서 그려지고 슬라이더로 표정·시선·팔이 움직인다.
2. 조립과 채널 계산이 파이썬과 일치하고, 그림 차이가 정한 기준 안에 든다.
3. 세 플랫폼의 프레임당 계산·그리기 시간이 있다. 이 숫자로 tiny-skia를 계속 쓸지 ThorVG·GPU로 바꿀지 정한다.

## 시험판 밖

연기 엔진, 모델 실행, 몸짓·기호·효과 재생, 두 아바타 한 화면, 스트리밍, 이진 형식, 내려받기·캐시, 배포(npm, CocoaPods/SPM, Maven).

## 위험

| 위험 | 대응 |
|---|---|
| tiny-skia CPU 그리기가 모바일에서 느림 | 시간을 재고, 모자라면 그리기만 ThorVG·GPU로 바꾼다 |
| 파이썬과 그림이 맞지 않음 | 조립·채널 값을 먼저 정확히 맞추고, 그림은 비율 기준으로 본다 |
| 리깅 저장소가 비어 있어 내보내기가 느림 | 내보내기는 미리 한 번. 시험판은 아이템 몇 개만 |
| 아이템 파일 크기 | 시험판에서 재고, 크면 이진 형식으로 |
