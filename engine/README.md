# 아바타 엔진 (시험판)

설계: `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md` · 계획: `docs/superpowers/plans/2026-10-03-engine-package-slice.md` · 연기 재생 설계: `docs/superpowers/specs/2026-10-07-engine-acting-player-design.md` · 연기 계획 만들기와 실시간 대화 설계: `docs/superpowers/specs/2026-10-08-engine-acting-planner-design.md`

> **앱(iOS·Android)에 엔진을 넣는 사람은 [`docs/engine-app-guide.md`](../docs/engine-app-guide.md)를 먼저 읽는다.** 어떤 상황에서 무엇을
> 부르는지, 지켜야 할 것, 패키지를 새로 받았을 때 앱이 할 일이 그 문서에 있다. 이 README는 엔진을 만들고 고치는 사람을 위한 것이다
> (내부 규칙, 파이썬과의 값 비교, 시험, 잰 숫자). 앱이 부르는 함수나 앱이 지켜야 할 것을 바꾸면 그 문서도 함께 고친다.

Rust + tiny-skia로 아이템별 묶음을 조립해 계산하고 그린다. 글(채팅 메시지)에서 두 아바타의 연기 계획을 기기에서 만들고, 메시지가 오는 대로 이어 붙여 시각에 맞춰 재생한다. 파이썬이 만든 연기 계획도 그대로 재생한다. 웹(wasm)·iOS·Android 예제 앱이 같은 코어를 쓴다.

## 새로 된 것
- **헤어 끝이 고개를 따라 휜다(3단계).** 스튜디오의 헤어 휨(`pipeline/hair_motion.py`: 정수리·이마 위는 고정, 끝이 고개를 따라 출렁이는 스프링)을 엔진이 같은 계산으로 한다(`core/src/hair.rs`). 묶음의 `hair/<아이템>.json`이 휘는 레이어(나눠 그린 스킨 레이어)와 뼈 둘(`<레이어>_mid`, `_tip`), 늘어진 길이를 주고, manifest의 `hairSettings`(아이템마다 앞·뒤의 따라가기·바람 세기)와 `hairRules`(스프링 상수)가 움직임을 정한다. 정해진 모션은 그 모션의 고개 움직임(`headChain`)으로, 연기 계획은 엔진이 만든 연기의 고개로 휜다. 연기에는 바람이 없다(스튜디오의 액팅·채팅 탭, 연기 점검과 같다). 재생을 갈아타면(계획 → 모션, 모션 → 계획, 계획 → 계획) 헤어는 앞 재생에서 있던 자리와 속도에서 이어 간다. 앱이 부를 함수는 없다: 묶음에 `hair/`가 있으면 저절로 휜다. 시험 `core/tests/hair.rs`(정해진 모션 37개 × 헤어가 휘는 시험 조합 8개의 프레임마다 파이썬 값과 비교: 최악 2.9e-5 px, 연기 샘플 8개 × 두 아바타: 최악 2.6e-3 px, 갈아탈 때 튀지 않음), `hair_render.rs`·`gpu_render.rs`(대표 그림 118장, 쉬는 자세에서 나눠 그린 헤어가 통째로 그린 것과 같음). 비교 페이지는 `fixtures.sh` 뒤 `cargo test --test hair_render`를 돌리면 `fixtures/out/hair_sheet.html`에 생긴다.
- **정해진 모션을 그대로 재생(코드 모션 37개, 2단계).** 스튜디오 모션 탭의 코드 모션(`motions.ALL` 전부)을 연기 계획이 아니라 그 모션 그대로 재생한다(설계 `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md`). 묶음 형식 버전 4의 `motions/<이름>.json`에 모션 타입별 클립(30fps 프레임마다 뼈·모프·투명도·색)이 들어 있고, `AvatarEngine::play_motion(name, at, blend)`가 그 아바타의 모션 타입 클립을 프레임 사이 직선 보간으로 재생한다(`core/src/motion.rs`). 연기와 동시에 재생하지 않는다: 모션을 재생하면 계획이 멈추고, 계획으로 돌아갈 때는 `playBlended`로 섞는다. 끝나면 마지막 프레임(쉬는 자세)에 머물고 `playing()`이 거짓이 된다. 그래도 엔진은 모션을 재생하는 상태라 다이얼(`setLook` 등)이 더해지지 않고 아이템 보조 모션도 `seek`을 따른다. 앱은 `playing()`이 거짓이 되면 `playBlended`(대기 계획)나 `play`·`stop`을 부른다(웹 예제가 그렇게 한다). 끝난 모션을 저절로 대기로 돌릴지는 모바일 FFI 단계에서 정한다. 아이템의 「한 번」 보조 모션은 모션의 시작에서 한 번 한다. 모션의 얼굴 구간(`faceSpan`) 동안 얼굴 아이템이 스튜디오처럼 흐려진다: 눈을 가리는 아이템은 거의 사라지고(불투명도 10) 안경 같은 다른 얼굴 아이템은 옅어진다(30). 구간 앞뒤 6프레임에 걸쳐 들어가고 나온다(`fragments.eye_cover_opacity`와 같은 키, `Controls.item_opacity`가 그 아이템 레이어의 불투명도를 대신한다). 연기에는 흐림이 없다. 웹(`playMotion`·`motionNamesJson`·`motionDuration`)과 웹 예제의 「모션 그대로」 줄에 있다. 모바일 FFI는 뒤 단계다(헤어는 3단계, 릴리즈한 디자이너 모션은 4단계에서 더했다). 모션 37개는 묶음에서 2.13 MB(gzip 0.25 MB)다. 시험 `core/tests/motion.rs`(사람·고양이 아바타로 모든 모션의 프레임마다 파이썬 값과 비교, 여섯 모션 타입의 클립을 데이터로 비교, 얼굴 아이템 흐림), `motion_render.rs`·`gpu_render.rs`(대표 프레임 그림: 모든 모션 × basic·coat, smile·cry·angry × 안경(gloves)·눈 가림(mask)), `tests/test_engine_bundle.py`(연기의 몸짓 클립 28개가 모두 그 코드 모션 클립을 몸짓 규칙으로 거른 것과 같은지: 다른 것 없음).
- **아이템의 보조 모션.** 날개 파닥임, 촛불 일렁임, 회전, 반짝임, 물총 방울, 꼬리 살랑임처럼 스튜디오에서 아이템이 혼자 움직이던 것(`pipeline/accessories.py`)을 엔진도 한다(`core/src/accessory.rs`). 묶음 `shared.json`의 `accessories`에 종류별 뼈(`acc_<종류>`)의 값이 30fps 프레임마다 들어 있다: 반복하는 것은 한 주기(30프레임, 양 끝 포함), 한 번만 하는 것(`accessories.ONCE_KINDS`: 동물 탈 귀, 라멘 김, 스카우터 숫자, 로켓 불꽃, TV 띠)은 60프레임, 꼬리 살랑임은 주기와 꼬리가 있는 아이템. 반복하는 것은 계획을 재생하는 동안 앱 시계(`seek`)로, 재생하지 않을 때는 `tick`이 더한 시간으로 돈다. 계획을 갈아타도 위상이 이어진다. 한 번만 하는 것은 그 아바타가 대사를 시작할 때마다 한 번 하고(앞의 것이 끝나기 전에 시작한 대사에서는 다시 하지 않는다), 듣거나 기다릴 때는 쉬는 자세다. 투명도로 움직이는 종류는 그 뼈에 붙은 레이어의 투명도를 바꾸고(`Controls.bone_opacity`), 꼬리 살랑임은 그 아이템의 꼬리 뼈에만 더한다(`Controls.item_bones`: 상자 `item016`과 고양이 `spitem003`도 `tail0` 뼈가 있다). 계획의 클립이 그 뼈를 움직이는 동안은 클립을 따른다. `accessories`가 없는 이전 묶음도 읽고, 그때는 아이템이 움직이지 않는다. 시험 `core/tests/accessories.rs`, 파이썬 `tests/test_engine_bundle.py`의 `test_the_secondary_motions_are_a_period_that_repeats_and_the_ones_done_once`(새 종류를 반복·한 번 어느 쪽에도 넣지 않으면 실패한다).
- **판정을 빠르게.** 다음 메시지 요청의 앞부분(지시문과 앞 대화)은 메시지가 오기 전에 정해진다. 엔진의 `judgeTalkStart`가 그것을 주고, `ActingModel.prepare`가 기다리는 동안 미리 읽어 두면 판정 때는 새 문장만 읽는다(앞부분이 실제 요청의 앞과 같은지는 `judge` 시험이 파이썬의 요청 500여 개로 본다). `generate`는 표정·의도·몸짓처럼 문법에 적힌 단어를 쓰는 중이면 나머지 글자와 쉼표를 추측해 한 번에 계산하고, 모델이 그 자리에서 고를 토큰과 같은 데까지만 받아들인다(`drafting`, 기본 켜짐: 고르는 토큰은 같다. 메모리를 토큰 단위로 되돌릴 수 없는 모델(recurrent·hybrid, 예전 Qwen v5)은 틀린 추측을 지울 수 없어 저절로 한 토큰씩 한다). 맥 GPU에서 메시지당 0.266초 → 0.212초(−20%). 어댑터 세기가 그대로면 다시 설정하지 않는다. `ActingModel` 시험 `testTheFasterAnswersAreTheServers`가 녹화된 60개 답과 견주고, `ACTING_BENCH=1`의 `testHowLongEachWayTakes`가 방식별 시간을 잰다.
- **메시지 연기 다시 보기.** `Performance.cut(bundle, from, to)`이 계획에서 앱 시계의 구간만 잘라 낸 조각을 준다. 그 구간에서 원래 계획과 같은 값을 내고(같은 시각에 놓으면 비트까지), 대사의 글은 빼고 시각만 남긴다. `startingAt(seconds)`로 그 시각부터 재생하고, 모바일에도 `toJson()`을 열어 앱이 조각을 디스크에 둔다. 저장과 용량 관리는 앱이 맡는다(iOS 예제의 `ReplayStore`). 「메시지 다시 보기」 절.
- **아이폰이 스튜디오와 같은 연기 3차 모델로 판정한다.** 모델은 Gemma 4 E2B 베이스(단어 목록을 81,861개로 줄인 2.09 GB. 처음에는 66,429개였고 번역 언어(베트남어·중국어·스페인어)를 더하며 늘렸다. 판정은 같다)에 연기 3차 어댑터(48 MB)를 얹은 것이다. 번역은 같은 베이스에서 어댑터를 끄고 돌리므로 합친 파일 대신 둘로 나눠 넣는다. 답 형식은 v6(v4 줄 뒤에 모델이 고른 몸짓)이다. `judgeRequest`·`judgeRead`가 형식(`JudgeFormat`)을 받고, 앞 대화 때문에 확신하지 못한 문장을 혼자 다시 묻는 `judgeAloneRequest`가 생겼다(`judgeRead`의 `alone`). `ActingModel`이 LoRA 어댑터를 얹고 요청마다 세기를 정한다. 「아이폰에서 연기 모델로 판정하기」 절.
- **GPU로 그리기(iOS).** iOS는 기기에 Metal이 있으면 아바타를 GPU로 앱의 `CAMetalLayer`에 바로 그린다(`GpuContext`, `GpuSurface`). GPU가 없거나 열리지 않거나 그리다 실패하면 앱은 지금까지처럼 CPU(`renderInto`)로 그린다. 자세·휨·색은 CPU와 같은 계산(`draw::frame`)이고, GPU는 그 모양을 삼각형으로 쪼개 그리기만 한다. 그래서 차이는 가장자리의 부드럽게 처리하는 방식뿐이다. Android(Vulkan 1.1 이상)는 다음 단계다. 「GPU 그리기」 절.
- **기다리는 동안의 연기와 연기 지시.** 스튜디오의 대본 줄 `{"wait"}`(대기)와 `{"direct"}`(연기 지시)를 옮겼다. 같은 대본이면 파이썬과 같은 계획이다(기준 대화 27개: 대기, 프리셋 23개 각각, 표정·부품·시선·고개 조합). 실시간 대화(`Chat`)에서는 메시지 사이의 빈 시간과 계획의 끝까지가 대기다. 두 아바타가 각자 대기 프리셋(둘러보기, 상대 힐끗, 갸웃 등 16개)을 가끔 하고 기다리는 동안 더 자주 깜빡인다. 메시지가 오면 하던 대기 동작을 끊고 시선을 0.25초에 걸쳐 앞으로 돌린다. 앱은 `direct`·`directPreset`으로 메시지 없이 지시하고(상대가 입력 중, 알림 등 이벤트 프리셋 7개), `"hold": "until released"` 지시는 다음 메시지나 `release`까지 유지된다.
- **차례를 기다리던 메시지 합치기.** 한꺼번에 표시하는 대화에서, 같은 쪽의 앞 메시지가 아직 시작하지 않았을 때 온 메시지는 그 메시지와 한 번에 연기한다(줄여서, 표정 변화 예산도 합친 것 전체에). 메시지마다 번호와 글은 그대로이고 묶음의 시간을 같이 갖는다.
- **아이폰에서 모델 측정.** iOS 예제의 「측정」이 스튜디오 서버의 답 60개를 기기 모델로 판정해 시간·메모리·발열·배터리와 답이 같은지를 `Documents/measure-<시각>.json`에 남긴다. 대화 중 판정마다 `Documents/acting-log.jsonl`에 한 줄씩 남긴다(글은 남기지 않는다).
- **기기에서 연기 계획 만들기.** 스튜디오 채팅 탭이 쓰는 파이썬의 연기자(`pipeline/acting.py`의 `perform`과 도우미)를 Rust로 옮겼다. 같은 대화를 주면 파이썬과 같은 계획이 나온다(도착 시각 없이 준 기준 대화 1,172개의 계획이 키 하나까지 같다. 비교한 것은 끝을 미루지 않은 계획이다. 앱이 `plans(now)`로 받는 계획은 끝을 지금 + 60초까지 미루므로, 파이썬 계획과는 그 계획의 끝에서 약 0.8초 앞까지 같고 그 뒤(파이썬이 눈을 쉬는 자리로 돌리고 멈추는 구간)는 다르다).
  - 옮긴 것: 문장 나누기(링크·이모지·줄임표), 대괄호 태그, 단어 규칙으로 감정 고르기, 레시피(표정 + 의도), 한 메시지의 표정 변화 수(감정 예산), 분위기 이어가기, 「한꺼번에 표시」로 줄이기, 말하는 쪽(표정이 말보다 먼저, 음절별 입 모양, 웃음, 강조, 질문, 고개, 윙크·메롱, 시선 피하기, 몸짓·기호·효과, 속마음), 듣는 쪽(끄덕임, 들은 내용을 따라 하는 표정, 반응), 전체 마무리(깜빡임, 눈 떨림, 쉴 때의 숨과 미세한 흔들림).
  - 옮기지 않은 것: 목소리(TTS)에 입 맞추기, 글자가 하나씩 흘러 들어오는 답(글자 단위 도착), 채팅이 아닌 대본(`me`가 없는 대본). 이런 입력은 오류로 돌려준다.
- **실시간 대화(`Chat`).** 메시지를 하나씩 받아 두 아바타의 계획을 만든다. 재생 중이던 시각 그대로 새 계획으로 갈아타고, 갈아타는 0.2초는 이전 값에서 새 값으로 섞는다. 파이썬에 없던 규칙(빈 시간, 시작 여유, 끝 미루기, 긴 대화 접기, 나와 상대 둘로 고정한 참가자)이 들어갔다.
- **모델 판정의 입력 자리.** `say`가 `labelsJson`으로 문장별 표정·의도·세기·확신을 받는다. 판정이 없으면 단어 규칙이 고른다.
- **아이폰에서 연기 모델로 판정하기.** 스튜디오가 메시지마다 쓰는 연기 모델(처음에는 v5, 1.3 GB)을 아이폰에서 돌려, 메시지를 연기하기 전에 문장별 표정·의도·세기를 판정한다. 일은 셋으로 나뉜다. 엔진이 모델에게 물을 요청(`judgeRequest`)을 만들고 모델의 답을 판정으로 읽는다(`judgeRead`). Swift 패키지 `ActingModel`(`engine/apple/ActingModel`)이 llama.cpp로 모델을 돌린다. iOS 예제가 판정 줄 세우기와 정책(걸러진 메시지, 모델이 없을 때)을 맡는다. Android와 웹에서는 모델을 돌리지 않는다. 만들지 않았고 만들지도 정하지 않았다(Kotlin 바인딩에는 엔진의 두 함수 `judgeRequest`·`judgeRead`가 있다).

## 만들기
묶음과 기준 그림은 커밋하지 않고 생성한다. 무엇을 하든 `engine/scripts/fixtures.sh`를 먼저 돌린다.

| 할 일 | 명령 |
|---|---|
| 묶음과 기준 | `engine/scripts/fixtures.sh` (약 1분 30초. 그중 약 1분은 파츠 v2 옷의 기준과 예제 옷 3벌). 기준이 어떤 파이썬 파일들에서 만들어졌는지 해시를 `engine/fixtures/out/sources.json`에 적는다 |
| 시험(맥) | `cd engine && cargo test` (속도는 `cargo test --release`). 파이썬 소스를 고친 뒤 `fixtures.sh`를 안 돌렸으면 `sources` 시험이 바뀐 파일 이름과 돌릴 명령을 알려 주며 실패한다 |
| 오래 걸리는 시험(`#[ignore]`) | `cd engine && cargo test --release -p avatar-engine --test chat -- --ignored --skip how_long` (약 3분 9초) |
| 계획·메시지 시간 재기 | `cd engine && cargo test --release -p avatar-engine --test planner_plans -- --ignored --nocapture`, `cargo test --release -p avatar-engine --test chat -- --ignored how_long --nocapture` |
| 카탈로그 전체 묶음 | `.venv/bin/python pipeline/engine_bundle.py --all` → `build/engine_bundle` (약 1분 30초). 고른 아이템만: `--items top/top003 hair/hair001 --out 폴더` |
| 전체 묶음 확인 | `cd engine && cargo test -p avatar-engine --release --test whole -- --ignored --nocapture` (모든 아이템을 읽고, 기본 아바타에 입혀 팔·다리를 움직여 그린다. 전체 묶음을 먼저 만든다) |
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh` → http://127.0.0.1:8790 (묶음 `bundle`과 샘플 대화 `chat_samples.json`을 함께 내준다) |
| 웹 맥과 같은 계획·그림 확인 | `node engine/web/test/parity.mjs` (`build-web.sh`가 만든 `pkg-node`와, `cd engine && cargo test`가 쓰는 `engine/fixtures/out/native/*`가 필요하다. 맥의 기준 파일은 커밋하지 않고 `cargo test`가 쓰므로 `cargo test`를 먼저 돌린다) |
| 웹 예제 시험 | `node engine/web/test/example_smoke.mjs` (가짜 시계로 메시지·샘플·30초 재계획·autodemo를 돌린다) |
| iOS | 순서대로: `engine/scripts/fixtures.sh`, `engine/scripts/build-llama-apple.sh`(`ActingModel` 패키지가 쓰는 `llama.xcframework`를 만든다. 없으면 패키지를 풀 수 없어 빌드가 실패한다), `engine/scripts/build-ios.sh`, 모델을 앱에 넣으려면 옆 저장소 tokki-models에서 `git lfs pull`(모델 파일 두 개, 「만들기와 모델 파일」), `cd engine/apple/Example && xcodegen generate`, Xcode에서 타깃의 서명 팀을 골라 실행 |
| iOS 시뮬레이터 빌드 | `xcodebuild -project AvatarExample.xcodeproj -scheme AvatarExample -destination 'platform=iOS Simulator,name=iPhone 15 Pro,OS=17.5' build` (`engine/apple/Example`에서) |
| Android | `engine/scripts/build-android.sh`, `cd engine/android && ./gradlew assembleDebug` (.aar는 아직 없고, .so와 바인딩이 예제 앱에 바로 들어간다. `build-android.sh`가 묶음과 `chat_samples.json`을 앱 assets로 복사한다) |
| 앱에 넘길 패키지 | 스튜디오의 「패키지」 탭에서 플랫폼을 고르고 「패키지 만들기」, 또는 `.venv/bin/python tools/engine_package.py [--platforms ios android] [--model [--no-model-file]]` → `build/engine_package/`. iOS는 Swift 패키지 `AvatarEngine`이고, 「iOS에서 연기 모델 사용」(`--model`)을 켜면 모델을 돌리는 Swift 패키지 `ActingModel`과 모델 파일(`ios/models/`, 베이스 2.09 GB와 연기 어댑터 48 MB, 먼저 tokki-models에서 `git lfs pull`)이 함께 들어간다. 모델은 둘 다 있어야 돈다. 앱이 모델 파일을 따로 내려받게 할 때만 「모델 파일 포함」을 끈다(`--no-model-file`). Android는 `.so` 3종과 Kotlin 바인딩이고, 둘 다 카탈로그 전체 묶음 `bundle/`이 들어간다. `package.json`에 만든 시각·커밋·아이템 수·파일 크기가 남는다. 카탈로그 전체 묶음을 스스로 만들므로 `fixtures.sh`는 필요 없다. Android는 `build-android.sh --libs 폴더`로 라이브러리와 바인딩만 만들어 예제 앱은 건드리지 않는다. 빌드가 실패하면 이전 패키지가 그대로 남는다. 앱에서 쓰는 법과 「바뀐 것과 앱이 할 일」을 적은 `docs/engine-app-guide.md`가 패키지 폴더에 `engine-app-guide.md`로 함께 들어간다(패키지를 만든 때의 문서) |

주의
- 처음 `build-web.sh`는 wasm-pack을 설치하느라 10분 넘게 걸린다.
- iOS 시뮬레이터는 `OS=17.5`를 적어야 이 맥에서 잡힌다.
- Android는 `JAVA_HOME`이 필요하다. Android Studio에 든 JDK를 쓴다: `export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"`. compileSdk는 34다.

## 파츠 v2 옷
파츠 v2 옷을 입히는 방법은 둘이다(`core/src/worn.rs`). 입힌 뒤에는 똑같이 쓴다.

- **아이템을 공용 파일에 얹기**: 엔진이 프레임마다 휘어 그린다(`core/src/v2`). 앱은 이것을 쓴다. 파일은 `tools/pose_rig_lab/v2_kit.js`가 만든다(`docs/parts-v2.md` 「엔진이 직접 그리기」).
- **미리 그려 둔 몸**(`avatar-v2-body`, `docs/parts-v2.md` 「데이터 내보내기」): 옷차림 하나의 모션을 프레임마다 그려 둔 파일. 코어와 웹에만 있다.

| | Rust | Swift / Kotlin | 웹(wasm) |
|---|---|---|---|
| 공용 파일 읽기 (한 번, 이 맥에서 약 13ms) | `V2Kit::from_json(bytes)` | `V2Kit(file:)` | `new V2Kit(bytes)` |
| 아이템 얹기 (약 1~2ms) | `WornBody::wearing(&kit, &[bytes, …])` | `WornBody(kit:items:)` | `WornBody.wearing(kit, [text, …])` |
| 미리 그려 둔 몸 읽기 | `WornBody::from_json(bytes)` | 없음 | `new WornBody(bytes)` |
| 입히기 / 벗기기 | `engine.wear(Some(body))` / `engine.wear(None)` | `engine.wear(body:)` / `engine.takeOff()` | `engine.wear(body)` / `engine.takeOff()` |

깨진 파일, 다른 버전, 같은 종류 둘은 오류다. 깨진 아이템 파일이 앱을 멈추지 않는지 `a_broken_item_never_panics`가 본다.

- 입히면 재생 중이던 것이 멈춘다. 앱이 계획을 다시 준다. 그 뒤에는 `play`, `play_blended`, `play_motion`, `seek`, 그리기(CPU · GPU)를 v1과 똑같이 부른다.
- 속도(이 맥, 545×763, CPU로 그리기까지 한 프레임): 엔진이 휘는 상하의 3.9ms, 일체형 4.2~4.4ms, 가장 무거운 편인 `setup017` 8.1ms. 미리 그려 둔 몸 1.4~1.7ms, v1 1.8ms. 모션은 30fps라 같은 프레임을 다시 그릴 때는 휘는 계산을 하지 않는다. **아이폰에서는 아직 재지 않았다.**
- 몸은 옷 데이터가, 얼굴 · 헤어 · 모자 · 안경과 숨쉬기는 엔진이 움직인다. 계획의 몸짓 `wave`는 옷의 `st_wave`나 `auto_wave`로 재생하고, 옷에 없는 몸짓은 몸이 쉬는 자세로 있다(지금 v2 모션이 없는 몸짓은 `chest` 하나).
- 몸짓이 끝나기 전에 다음 몸짓이나 다른 계획이 오면, 하던 모션의 가까운 쪽 끝(쉬는 자세)으로 8~20프레임에 돌아간 뒤 다음을 시작한다. 그래서 다음 몸짓은 최대 0.67초 늦고, 그동안 얼굴은 먼저 바뀐다.
- `motion_names`와 `play_motion`은 입은 옷의 모션이다. 묶음의 모션은 벗기 전에는 재생하지 않는다.
- 페이지와 다른 점: 색종이와 감사 하트를 v1처럼 맨 앞에 그린다(페이지는 머리 뒤). 몸짓의 세기(`size`)는 몸에 반영하지 않는다. 팔 · 다리 다이얼은 몸을 움직이지 않는다.
- 헤어는 연기의 고개를 따라 휘고, 옷 모션이 기울인 고개는 따르지 않는다(모션을 그대로 재생할 때는 따른다).
- 등과 손의 아이템: 엔진이 휘는 옷에서는 엔진이 v2의 손 · 몸통을 따라 놓는다. 꼬리는 앱의 시계로 흔들린다(페이지는 모션의 얼굴 속도로 흔들고 그 얼굴 모션의 꼬리 동작도 더한다). 든 것이 사라지는 4프레임 동안 엔진은 조각마다 투명하게 해서 겹친 조각이 비친다(페이지는 통째로 투명하게 한다). 미리 그려 둔 몸에는 내보낼 때 든 것이 그려져 있다.
- 시험: `cargo test --test worn`이 페이지가 그린 같은 아바타와 60프레임을 두 방법 모두로 비교하고(기준 0.4%, 색종이와 사라지는 중인 바벨 0.7%), 대화 연기 중에 끊었을 때 튀는 프레임이 없는지 본다.
  `cargo test --lib v2::`는 몸의 도형을 페이지의 것과 하나씩 비교한다. 기준은 `engine/fixtures/worn_reference.py`가 만든다.
  페이지(`page.html`)나 `parts_v2_body.py`를 고치면 `fixtures.sh`를 다시 돌린다. `sources` 시험은 이 파일들을 보지 않는다.
- 보기: 웹 예제의 「v2 아이템」에서 상의 · 하의 · 신발 · 양말이나 한 벌을 고르고 「입기」(엔진이 휨). 미리 그려 둔 몸은 「v2 옷」에서 옷을 고르고 「입기」, 또는 스튜디오에서 내보낸 `v2_<모션>_data.json`을 「내보낸 파일 열기」로 연다. 「지시」 옆의 상대 · 나가 입을 아바타다.

## 연기 재생
연기 계획은 두 곳에서 온다. 파이썬 파이프라인이 만든 JSON(대본 하나, 아바타 하나에 JSON 하나)을 읽거나, 엔진이 글에서 직접 만든다(`Chat`). 어느 쪽이든 엔진은 앱이 주는 시각의 순간을 그린다. 엔진에는 타이머가 없다. 시계는 앱이 가진다. 같은 시각을 두 엔진에 주면 두 아바타가 맞물리고, 일시정지·되감기는 앱이 넣는 시각만 바꾸면 된다.

| | Swift / Kotlin | 웹(wasm) |
|---|---|---|
| 계획 읽기 | `Performance(json:)` (깨졌거나 형식 버전이 다르면 오류) | `new Performance(bytes)` |
| 전체 길이(초) | `duration()` | `.duration` |
| 대사 목록 | `lines()` → `SpokenLine`(`number`, `mine`, `text`, `start`, `end`) | `linesJson()` (JSON 문자열) |
| 그 시각에 말하는 대사 | `said(seconds:)` → `Said`(`line`: 대사의 번호, `chars`: 말한 글자 수), 없으면 nil | `saidLine(seconds)` (없으면 -1), `saidChars(seconds)` |
| 재생 시작 | `engine.play(performance:)` (던진다) | `engine.play(performance)` |
| 재생 중인 시각에서 새 계획으로 갈아타기(섞기) | `engine.playBlended(performance:blend:)` | `engine.playBlended(performance, blend)` |
| 지금 몇 초인지 | `engine.seek(seconds:)` | `engine.seek(seconds)` |
| 재생 끝 | `engine.stop()` | `engine.stop()` |
| 재생 중인지 | `engine.playing()` | `engine.playing()` |
| 계획을 JSON으로 | `toJson()` | `toJson()` |
| 앱 시계의 구간만 잘라 낸 조각(다시 보기) | `cut(bundle:from:to:)` (던진다) | `cut(bundle, from, to)` |
| 같은 계획을 그 시각부터 | `startingAt(seconds:)` (던진다) | `startingAt(seconds)` |

`play`는 계획의 처음에서 시작하고, `seek` 뒤 `renderInto`(웹은 `render`)로 그 순간을 그린다. `playBlended`는 지금 `seek`로 가 있는 시각에서 새 계획을 이어받고, 0.2초 동안 이전 계획의 값에서 새 계획의 값으로 섞는다. UniFFI는 같은 이름의 메서드 둘을 내보내지 못해서 Swift·Kotlin에서도 `play`와 이름이 다르다.

웹에서 이 클래스는 `Performance`라는 이름으로 내보내진다. 브라우저의 전역 `performance` 객체(시간 재는 `performance.now()`)와 이름이 겹치니 가져올 때 다른 이름으로 바꿔 쓸 수 있다(`import init, { Performance as Plan } from './pkg/avatar_web.js'`).

- 0보다 작은 시각은 계획의 처음, 끝을 넘으면 마지막 프레임으로 본다. 숫자가 아닌 값과 무한대(`±inf`)도 계획의 처음이다. 계획에는 원점(`origin`, 앱 시계로 계획의 0초)이 있고 `seek(now)`는 계획 안의 `now - origin`을 본다. 파이썬이 만든 계획의 원점은 0이다.
- 재생 중 `setLook`·`setChannel`·`setFeeling`의 값은 계획의 값에 더해진다. 감정 다이얼은 얼굴의 모든 부위에 더해진다. 다이얼 값은 앱이 `tick(dt)`나 `snap()`을 부를 때만 따라온다(값을 넣는 것만으로는 그림이 바뀌지 않는다). `setArm`·`setLeg`는 무시한다(몸짓 클립과 겹치면 팔이 튄다).
- `play`·`playBlended`는 계획이 쓰는 몸짓·기호·효과·채널·감정이 묶음에 없으면 오류를 낸다. 이때 엔진은 재생하던 것을 그대로 둔다.
- `playBlended`의 섞는 시간(`blend`)은 0~10초다(0은 `play`와 같다). 숫자가 아니거나 10초를 넘으면 오류이고 엔진은 그대로다.
- 길이가 1시간(3,600초)을 넘거나 시각이 -3,600~7,200초 밖에 있는 계획은 읽을 때 거절한다.
- 재생하지 않을 때는 이전과 같다. 넣은 값을 따라가며 그린다(`tick`).

### 메시지 다시 보기 (계획 자르기)
`cut`은 파이썬에 없고 엔진에만 있다(`core/src/performance.rs`, 시험 `core/tests/replay.rs`). 앱이 쓰는 법은 `docs/engine-app-guide.md` 3.14.

자른 조각이 그 구간에서 원래 계획과 같은 값을 내도록 이렇게 자른다.
- 계획의 시간은 그대로 두고 원점만 옮긴다(`origin - from`: 조각의 0이 앱 시계 0에 온다). 숨쉬기와 미세 흔들림(`alive`)은 계획의 시각과 길이로
  정해지므로, 시간을 0으로 당기면 위상과 끝의 잦아듦이 달라진다. 길이(`duration`)도 그대로 둔다.
- 곡선(단조 3차)은 한 키의 기울기가 양옆 키를 읽으므로, 구간 앞쪽 마지막 키의 하나 앞부터 뒤쪽 첫 키의 하나 뒤까지 남긴다. 구간은 그 순간이
  읽는 시각만큼 넓힌다: 부위별 지연(`regionLag`), 시선을 따라가는 머리(`gazeFollowLag` + 표본 간격), 몸 움직임을 잇는 앞뒤 프레임.
- 숨의 빠르기(`body` 층의 `breath`)는 위상을 0초부터 프레임마다 더하므로 처음부터 남긴다.
- 몸짓 트랙(`pulses`)은 구간 앞에서 0으로 끝났거나 구간 뒤에서 0으로 시작하면 뺀다. 채널 이름은 남긴다(값이 0이어도 계획이 이름을 가지면
  얼굴 규칙이 달리 읽는 채널이 있다).
- 몸짓·기호는 묶음의 클립 길이(모든 모션 타입 중 가장 긴 것)로 구간에 걸치는 것만, 효과는 시작·끝으로 걸치는 것만 남긴다. 통째로 하는 감정
  모션(`whole`)은 다음 표정(`until`)까지 남긴다(그때까지 얼굴이 걸린다).
- 대사는 구간에 걸치는 것만 남기고 글을 빈 문자열로 바꾼다. 시각과 글자별 시각은 그대로다.

| 확인 | 결과 |
|---|---|
| 파이프라인 계획 14개(샘플 7개 × 나·상대, 몸짓·기호·효과·통째 감정 모션 포함), 대사마다 앞 1초·뒤 1.5초, 조합 `basic`·`gloves`, 60fps와 그 사이 순간 | 조각을 같은 시각에 놓으면 컨트롤이 비트까지 같다 |
| 실시간 대화 계획(샘플 대화 8개 × 나·상대, 조각 60개) | 1e-4 안에서 같다(대화의 원점이 0이 아닐 때 원점을 옮기는 덧셈의 오차) |
| 조각을 5000.25초로 옮겨 재생 | 1e-3 안에서 같다. 오차로 생긴 1e-17 크기의 모양·1e-25 크기의 색 변화는 쉬는 값과 같게 본다 |
| 모바일 바인딩: 조각을 JSON으로 쓰고 다시 읽어 100초에 재생 | 그린 픽셀이 같다 |
| 크기(같은 조각 60개) | 메시지를 담은 계획이 평균 38,831바이트, 조각이 8,023바이트 |

### 대사의 말하는 사람
계획의 `lines`에서 `mine`은 그 계획이 속한 아바타가 한 대사면 참, 그 대화 상대가 한 대사면 거짓이다(`number`는 계획 안의 순서). 한 대화의 두 계획(나·상대)에는 같은 대사가 들어 있다. 라이브 대화(`Chat`)의 `lines()`에서는 `mine`이 「내가 한 말」이고 `number`는 대화 전체에서 이어지는 번호다. 말한 글자 수는 코드 포인트로 센다(파이썬이 글자를 세는 방식과 같다).

## 실시간 대화 쓰는 법
앱에서 쓰는 순서를 상황별(채팅방에 들어갈 때, 메시지가 올 때, 기다릴 때, 연기를 중단할 때 등)로 정리한 것은
[`docs/engine-app-guide.md`](../docs/engine-app-guide.md)에 있다. 여기에는 세 플랫폼(Swift·Kotlin·웹)의 함수와 세부 규칙을 적는다.

`Chat`은 메시지를 받아 둘의 계획(`ChatPlans`: 나와 상대)을 준다. 앱이 하는 일은 세 플랫폼에서 같고, 이름과 핸들을 닫는 방법(웹은 `free()`, Kotlin은 `ChatPlans`에 `destroy()`, Swift는 따로 없음)이 다르다.

1. 대화를 열 때 `Chat`을 하나 만든다. 시계는 앱이 가진다. 대화를 연 뒤 계속 흐르는 시각 하나(초)를 `say`·`plans`·`seek`에 같이 준다. 되돌리거나 새로 시작하지 않는다(새 대화는 새 `Chat`).
2. 메시지가 오면 `say`에 누가 말했는지, 글, 도착 시각을 준다. `say`가 돌려주는 숫자는 그 대사의 번호다(대화 안에서 이어지고 다시 쓰지 않는다).
3. `say`를 부른 뒤마다, 그리고 메시지가 없어도 30초마다 `plans(now)`를 부른다. 계획은 지금부터 60초 뒤까지(대사가 더 길면 그 끝까지) 만들어져 기다리는 동안에도 숨쉬고 깜빡인다. 40초 안에 다시 계획하면 나중에 부른 `plans`의 `now`보다 앞은 두 계획이 같다.
4. 새 계획을 두 엔진에 `playBlended(…, 0.2)`로 준다. 지금 그리던 시각에서 0.2초 동안 이전 값에서 새 값으로 섞여 튀지 않는다. 그 전에 두 엔진에 `seek(now)`를 해 둔다.
5. 매 프레임 `seek(now)` 뒤 그린다.
6. 말풍선은 `chat.lines()`와 `chat.said(now)`로 만든다. `lines()`는 아직 접지 않은 구간의 대사들(이 문서에서 「창」)만 돌려준다. 긴 대화가 접히면(쉬는 중에 600초가 넘은 대화는 뒤의 줄만으로 다시 계획한다) 앞쪽 대사는 사라지므로, 지난 메시지 목록은 앱이 `say`가 돌려준 번호로 직접 가진다. `said(now)`는 지금 말하는 대사의 번호와 말한 글자 수다. 강제로 접힌 뒤에는 이어받은 첫 줄이 시작할 때까지 `said(now)`가 비어 있으므로, 창의 첫 번호(`lines()[0].number`)보다 작은 번호의 메시지는 다 말한 것으로 보여 준다(창이 비어 있으면 `lines()[0]`은 없다). 말풍선에 보일 글과 글자 수는 앱이 보낸 글이 아니라 `lines()`의 `text` 기준으로 센다. 엔진이 대괄호 태그를 뗀 글이기 때문이다. 같은 대화의 `Performance`가 가진 `lines()`·`said()`는 그 계획의 시간(원점 기준)으로 답하고 원점은 밖으로 나오지 않으니, 대화에서는 `chat`의 것을 쓴다.
7. 연기를 중단하려면 `chat.interrupt(now)`를 부른다. 말하던 메시지는 그 자리에서 끊기고 줄 서 있던 메시지는 연기하지 않는다. 참을 돌려주면 `plans(now)`로 계획을 다시 받아 두 엔진에 `playBlended(…, chat.interruptBlend())`로 준다. 두 아바타가 그 시간(0.4초) 동안 쉬는 얼굴·쉬는 자세로 섞여 넘어가고, 그 뒤에는 숨쉬고 깜빡이며 기다린다. 거짓이면 이미 기다리는 중이라 할 일이 없다. 중단한 뒤 `lines()`는 비고 `said(now)`는 없으므로, 끊긴 메시지와 연기하지 않은 메시지는 다 말한 것으로 보여 준다. 그 뒤의 `say`는 평소와 같다.
8. 메시지 없이 아바타에게 시키려면 `chat.direct(who, directionJson, now)`나 `chat.directPreset(who, id, now)`를 부르고 계획을 다시 받아 `playBlended(…, 0.2)`로 준다. 지시는 도착하고 0.3초(`Live::direct_margin`: 대기 동작을 끊은 시선이 돌아오는 0.25초 + 0.05초) 뒤에 시작한다. 형식은 스튜디오의 연기 지시와 같다(`{"gaze"?: {"to", "each"?, "order"?, "natural"?, "repeat"?}, "head"?: [...], "feel"?: {"name", "level"?}, "parts"?: {...}, "hold"?: 초 | "until released"}`). 프리셋 id는 `chat.presets("event")`(앱이 지시하는 9개: 시선·고개만 쓰는 7개와, 표정과 감정 모션을 쓰는 전송 실패·응답 대기 중), `chat.presets("motion")`(모션 탭의 표현을 단독으로 연기하는 30개)와 `chat.presets("idle")`(아바타가 스스로 하는 16개)로 얻는다. `"hold": "until released"`인 지시(시선·고개만)는 다음 메시지나 다른 지시가 오거나 `chat.release(who, now)`를 부를 때까지 유지된다. `release`가 거짓이면 그 아바타가 유지 중인 지시가 없는 것이다. 지시도 번호를 받고 `lines()`에 글 없는 줄로 나온다.
9. 오류가 나면(`say`, `plans`, `interrupt`, `playBlended`) 대화와 엔진은 부르기 전 그대로다. 오류 메시지에는 쓴 글이 들어가지 않는다. 오류는 두 가지로 나뉜다. `Refused`는 앱이 준 값을 받지 않았다는 뜻이다. `Chat`을 만들 때와 `say`·`plans`·`playBlended`에 준 것이 대상이다: 글이 길다, 시각이 이상하다, 너무 밀렸다, 태그를 읽을 수 없다, `labelsJson`이 읽히지 않거나 그 안의 감정·표정 이름을 묶음이 모른다, 말 빠르기가 0이거나 범위 밖이다, 섞는 시간이 범위 밖이다, 웹에서 시드가 정수가 아니다. 바뀐 것이 없으니 메시지를 화면에 보이고 사용자가 쓴 글을 입력창에 남긴 채 계속 쓰면 된다. `Engine`은 그 밖의 모든 오류(깨진 묶음이나 계획, 묶음에 없는 몸짓·기호·효과·채널 이름이 든 계획을 `play`하기, 한 번 꺼낸 웹 계획을 또 꺼내기, JSON이 아닌 조합)로, 앱이 고쳐야 할 문제다. Swift는 `MobileError.Refused` / `.Engine`, Kotlin은 `MobileException.Refused` / `.Engine`, 웹은 던져진 `Error`의 `name`이 `"Refused"` / `"EngineError"`다.

Swift:
```swift
let chat = try Chat(bundle: bundle, rate: nil, atOnce: true, seed: 0)   // rate: nil이면 연기자의 말 빠르기
let number = try chat.say(who: .me, text: "와 진짜 오랜만이야!", at: now, labelsJson: nil)   // UInt64. 던지는 것: MobileError.Refused(message:) 또는 .Engine(message:)
let plans = try chat.plans(now: now)                       // ChatPlans { me, other }
try meEngine.playBlended(performance: plans.me, blend: 0.2)
try otherEngine.playBlended(performance: plans.other, blend: 0.2)
// 매 프레임: engine.seek(seconds: now) → renderInto(...)
let lines = chat.lines()                                   // [SpokenLine] 지금 창만
if let said = chat.said(now: now) { /* said.line: 번호, said.chars: 말한 글자 수 */ }
if try chat.interrupt(now: now) {                           // 연기 중단: 참이면 계획을 다시 받아 섞는다
    let waiting = try chat.plans(now: now)
    try meEngine.playBlended(performance: waiting.me, blend: chat.interruptBlend())
    try otherEngine.playBlended(performance: waiting.other, blend: chat.interruptBlend())
}
```

Kotlin:
```kotlin
val chat = Chat(bundle, null, true, 0uL)                   // rate, atOnce, seed
val number = chat.say(Who.ME, "와 진짜 오랜만이야!", now, null)   // ULong. MobileException.Refused 또는 .Engine을 던진다
val plans = chat.plans(now)                                // ChatPlans(me, other): Disposable
meEngine.playBlended(plans.me, 0.2)
otherEngine.playBlended(plans.other, 0.2)
plans.destroy()                                            // 안 닫으면 메모리가 GC 때에야 풀린다
// 매 프레임: engine.seek(seconds) → renderInto(...)
val lines = chat.lines()                                   // List<SpokenLine>
val said = chat.said(now)                                  // Said(line, chars)?
if (chat.interrupt(now)) {                                 // 연기 중단
    val waiting = chat.plans(now)
    meEngine.playBlended(waiting.me, chat.interruptBlend())
    otherEngine.playBlended(waiting.other, chat.interruptBlend())
    waiting.destroy()
}
```

JS(wasm):
```js
const chat = Chat.with(bundle, null, true, 0);             // new Chat(bundle)도 된다(기본값)
const number = chat.say(true /* 내가 한 말 */, '와 진짜 오랜만이야!', now, undefined);  // number. 던진 Error의 name: 'Refused' | 'EngineError'
const plans = chat.plans(now);                             // ChatPlans
const me = plans.takeMe(), other = plans.takeOther();      // 한 번씩만(두 번째는 던진다)
meEngine.playBlended(me, 0.2);
otherEngine.playBlended(other, 0.2);
me.free(); other.free(); plans.free();                     // 엔진이 계획을 복사해 갖는다
const lines = JSON.parse(chat.linesJson());                // [{number, mine, text, start, end}]
const line = chat.saidLine(now), chars = chat.saidChars(now);   // line은 없으면 -1
if (chat.interrupt(now)) {                                 // 연기 중단
  const waiting = chat.plans(now);
  const me = waiting.takeMe(), other = waiting.takeOther();
  meEngine.playBlended(me, chat.interruptBlend());
  otherEngine.playBlended(other, chat.interruptBlend());
  me.free(); other.free(); waiting.free();
}
```

- `atOnce`(기본 참): 메시지 글이 한꺼번에 뜨는 채팅 방식이다. 메시지를 말하는 대로 연기하면 걸릴 시간(문장마다 그 감정의 말 빠르기로 말하는 시간과 문장 사이 쉼의 합)이 3.9초(`AT_ONCE_SPAN`)를 넘으면, 그 안에 들어오도록 문장을 줄여 연기한다. 한 번 잰 예로, 960자 메시지가 시작해서 끝날 때까지 4.4초 걸렸다(최종 점검의 측정 하나). 거짓이면 말하는 대로 연기하고 글은 `said`의 글자 수만큼 보여 준다. 이때 긴 글 하나가 대화를 몇 분 붙잡을 수 있다(2,000자 글: `"가."` × 1,000은 597초 동안 말하고 그 뒤 메시지가 298초 동안 거절되며, `"메롱. "` × 500은 1,076초 동안 말하고 777초 동안 거절된다. 밀린 메시지를 저절로 건너뛰지는 않는다. 앱이 `interrupt`로 연기를 중단할 수 있다).
- `seed`(선택): 눈 깜빡임·눈 떨림의 리듬을 정한다. 대화마다 다른 수를 주면 새 대화가 앞 대화와 같은 타이밍으로 깜빡이지 않는다. 안 주면 0이다. 접힐 때마다 시드가 바뀐다. 대화 번호 같은 작은 수 대신 해시를 준다(웹·iOS 예제는 한 번에 대화를 하나만 열어서 단순한 번호를 쓰고, Android 예제가 해시를 쓴다). 상대 아바타는 시드 + 4를 쓰고 접을 때마다 8이 더해지므로, 작은 수를 주면 대화 N의 상대와 대화 N+4의 나가 같은 리듬을 갖는다.
- `at`(선택, 초): 메시지가 도착한 앱 시계다. 없으면 앞 줄이 끝난 바로 뒤에 시작한다. 대화 전체를 한 번에 주는 샘플 재생이 그렇게 한다(이렇게 준 대화는 스튜디오 채팅 탭과 같은 연기다. 단 계획의 끝에서 약 0.8초 앞부터는 파이썬과 다르다). `at`은 앞 메시지의 `at`보다 앞설 수 없다. 앱 시계보다 앞선 `at`은 되돌릴 수 없다. 예를 들어 `at`을 3,603초로 주면 대화의 원점이 거기로 옮겨 가서, 그 뒤 메시지는 줄을 서다가 약 70개째에 거절되고 그동안 아바타는 계획의 처음에 서 있다. `at`, `plans(now)`, `seek(now)`는 같은 시계에서 와야 하고, 잘못 줬으면 새 `Chat`을 만든다.
- `labelsJson`: 모델 판정을 넣는 자리다. 멤버는 `emotion`, `intensity`, `beats`, `hidden`, `reaction`이고 모르는 멤버는 거절한다. 감정·표정·의도 이름이 묶음에 없으면 `say`가 `Refused`로 거절한다. 100,000바이트까지. 없으면(null) 단어 규칙이 고른다.
- 거절하는 입력: 글 2,000 코드 포인트 초과, `at`이 숫자가 아니거나 음수이거나 10억 초 초과, 앞 메시지의 도착 시각보다 앞선 `at`, 말 빠르기 0이나 1~40 음절/초 밖, 이미 계획한 줄이 `at`보다 300초 넘게 뒤에 끝나는 경우(너무 밀린 메시지), 한 계획에 담을 수 없는 줄 수, 읽을 수 없는 대괄호 태그.
- **대괄호는 태그다.** 사용자가 쓴 `[...]`는 스튜디오처럼 연출 태그로 읽는다. 말하지도 않고 말한 글자 수에 넣지도 않으며, 줄의 `text`에서 빠진다: `"[공지] 내일 모임 있어"`는 `"내일 모임 있어"`로, `"안녕 [웃음] 반가워"`는 `"안녕  반가워"`로 연기된다. 감정 이름 뒤에 숫자가 아닌 것이 오는 태그(`"[기쁨:abc] 좋아"`)와 이름이 빈 태그(`"[:] 하하"`, `"[ ] 우유 사기"`)는 `say`가 `Refused`로 거절한다. 사용자가 친 글을 그대로 넘기는 앱은 대괄호를 어떻게 할지 정해야 한다(이스케이프하거나, 지우거나, 거절 메시지를 보여 준다). 이 엔진은 어느 쪽도 정하지 않았다.
- 웹에서 wasm이 내준 핸들(`Chat`, `ChatPlans`, `Performance`)은 쓰고 나면 `free()`한다. 메시지마다 계획 한 쌍을 만들므로 안 하면 샌다. Kotlin은 `playBlended` 뒤에 `ChatPlans`를 `close()`한다.
- 계획 만들기는 몇 ms가 걸리지만 대화에 계획 안의 줄(아직 접지 않은 구간의 줄)이 많을수록 늘어난다. 맥 release에서 5줄이면 메시지당 1.9 ms, 60줄이면 26 ms다. 쉬지 않고 오가는 대화가 강제 접기 직전에 가장 느려서 메시지 하나에 98 ms(기본 말 빠르기), 170 ms(초당 40음절)까지 걸렸다(최종 점검에서 맥 release로 잼). 2,000자짜리 글 하나가 `say`에 107 ms(`"좋아. 슬퍼. "` 반복을 말하는 대로), 56 ms(`"a."` × 1,000을 한꺼번에)를 쓰고, 그 글이 아직 접히지 않은 줄 안에 있는 동안 `plans`도 그만큼 든다. 실제 앱에서는 UI 스레드가 아닌 곳에서 부르는 것이 맞다. Swift·Kotlin의 `Chat`과 `AvatarEngine`은 안에 뮤텍스를 가져서 다른 스레드에서 불러도 된다. 다만 UniFFI 0.28이 만든 Swift 클래스에는 `Sendable` 표시가 없어서 Swift 6의 엄격한 동시성 검사에서는 앱이 `@unchecked Sendable`을 붙여야 한다. 모바일 바인딩의 `Chat`은 말풍선에 쓰는 줄 목록을 계획과 다른 잠금에 따로 둔다. 그래서 계획을 만드는 동안에도 UI 스레드의 `said()`·`lines()`·`startMargin()`·`interruptBlend()`는 기다리지 않는다(`lines()`·`said()`는 마지막으로 바뀐 때의 내용이다. `api.rs`의 `what_is_said_is_read_without_waiting_for_a_plan_being_made`: 바꾸기 전에는 읽기 하나가 16.9 ms를 기다렸고 지금은 0.006 ms). iOS·Android 예제는 `say`·`plans`를 계획 스레드 하나에서 차례로 부르고, 계획은 메인 스레드에서 두 엔진에 준다. 계획을 기다리는 사이 새 대화가 열리면 늦게 온 계획은 버린다. `-long-chat`(iOS)과 `--ez longchat true`(Android)는 짧은 메시지 40개를 1.5초 간격으로 보낸다. iOS 시뮬레이터에서는 계획이 최대 17.8 ms, 메인 스레드 프레임이 최대 0.6 ms였다. 0.3초 간격 80개로 보냈을 때는 계획 55 ms, 메인 스레드 0.9 ms였다. iPhone 14 Pro에서는 계획이 최대 22.3 ms, GPU로 그리는 동안 메인 스레드 프레임이 최대 0.1 ms였고 초당 53프레임 이상을 보였다(40개 모두 연기). Android 에뮬레이터에서는 계획이 최대 312 ms였는데, 그 1초 동안 메인 스레드의 가장 긴 프레임은 60 ms였다(에뮬레이터는 메시지가 없을 때도 20~50 ms로 들쭉날쭉하다). 웹은 스레드가 하나다. Worker에서 계획하려면 Worker가 wasm 인스턴스를 따로 갖고 `toJson()`으로 낸 계획을 메인에서 `new Performance(bytes)`로 읽어야 하는데, 이 방법은 만들어 보지도 재어 보지도 않았다. 웹 예제는 UI 스레드에서 계획한다.

## 실시간 대화의 규칙
파이썬에 없는 규칙이다. 모두 「이미 재생한 부분은 새 메시지가 바꾸지 않는다」를 지키려는 것이다. 새로 도착한 줄이 양보한다.

| 규칙 | 값 | 이유 |
|---|---|---|
| 시작 여유: 도착한 줄은 `max(앞 줄이 끝난 시각, 도착 시각 + 여유)`에 말하기 시작한다 | 1.1초(`start_margin`: 줄이 자기 시작보다 앞에 놓는 가장 이른 키 1.05초 + `MARGIN_SLACK` 0.05초) | 표정의 앞당김·놀람·몸짓의 앞당김이 도착 전의 프레임을 건드리면 이미 재생한 것이 바뀐다 |
| 빈 시간의 쉬는 얼굴: 앞 줄이 끝나고 다음 줄까지 `EASE_IN` + 0.3초(`GAP_REST`)보다 비면 쉬는 얼굴로 돌아가고, 다음 표정은 쉬는 얼굴에서 다시 들어온다(깜빡임·끄덕임 포함) | 0.3초 | 파이썬이 대본 끝에서 하는 것과 같다. 짧게 비면 쉬는 얼굴로 갔다 되돌아오는 눈에 띄는 흔들림이 생긴다 |
| 끝 미루기: 계획은 `max(대사가 끝나는 시각, 지금 + 60초)`까지 | `HORIZON` 60초 | 기다리는 동안에도 숨·깜빡임·눈 떨림이 이어져야 한다 |
| 다시 계획해도 바뀌지 않는 범위: 계획의 끝 5초는 확정이 아니다. 40초 안에 다시 계획하면 나중에 부른 `plans`의 `now` 이전은 두 계획이 같다 | `UNSETTLED` 5초, `ASK_WITHIN` 40초 (실제로 달라지기 시작한 곳은 이른 계획의 끝에서 0.90초 앞) | 계획의 끝은 눈의 흐름이 쉬는 자리다. 뒤의 계획이 거기서 이어받는다. 앱은 30초마다 다시 계획한다 |
| 접기(쉴 때): 원점부터 600초가 지나고, 두 계획이 각자의 끝을 2초 지났고, 그 순간부터 0.1초 뒤까지(네 구간으로 나눠 다섯 시점에서 본다) 눈이 감기는 정도가 0.01 미만이면 지금을 새 원점으로 삼고 뒤의 줄로만 다시 계획한다. 줄 번호, 두 아바타의 분위기와 누가 물었는지, 각자 마지막으로 들은 말, 최근의 몸짓·기호, 시드(8이 더해진다)를 이어받는다. 마지막 표정은 이어받지 않는다(접은 뒤는 쉬는 얼굴에서 연다) | `FOLD_AFTER` 600초, `FOLD_IDLE` 2초, `FOLD_CLEAR` 0.1초, `FOLD_EYES` 0.01(눈 감김) | 대화가 길어도 계획 길이와 계획 만드는 시간이 한없이 커지지 않게 한다 |
| 강제 접기: 쉬지 않는 대화는 1,200초에 접는다. 말하던 줄은 잘리고 아직 시작하지 않은 줄은 접은 뒤의 계획으로 이어받는다. 접은 뒤의 계획은 쉬는 얼굴에서 열려서(마지막 표정은 이어받지 않는다) 다음 줄이 같은 표정이어도 깜빡임·끄덕임과 함께 새로 들어온다 | `FOLD_FORCED_AFTER` 1,200초 | 계획에는 키 20만 개(`MAX_KEYS`) 상한이 있고 말하는 동안 1초에 키 약 100개가 쌓인다 |
| 밀림 한도: 이미 계획한 줄이 새 메시지의 `at`보다 300초 넘게 뒤에 끝나면 `say`가 거절한다. 그 메시지가 강제 접기를 일으키면 접고 난 뒤 남은 줄로 잰다 | `BACKLOG` 300초 | 메시지를 한 줄씩 차례로 연기하므로 밀림을 제한하지 않으면 계획이 상한(3,600초)에 닿는다. 건너뛰기는 만들지 않았다 |
| 헤어 이어 가기: 재생을 갈아타면 새 재생의 헤어는 앞 재생의 그 순간 스프링(자리와 속도)에서 시작하고, 첫 프레임을 쉬는 모양으로 두지 않는다. 섞는 동안 고개 움직임은 앞 재생과 섞은 값이다. 갈아탄 시각보다 앞으로 `seek`하면 갈아탄 순간의 모양에 머문다. 바람의 돌풍은 스프링이 아니라 모션의 곡선이라 이어 가지 않고, 섞는 동안 모션의 비율과 함께 빠진다 | 섞는 시간(`blend`) | 파이썬은 대본 하나를 처음부터 끝까지 계산하고 갈아타지 않는다. 쉬는 모양에서 다시 시작하면 갈아타는 순간 헤어가 튄다 |
| 참가자 고정: 처음부터 나와 상대 둘 | `CHAT_SIDES` | 파이썬은 말한 사람만 센다. 한 사람이 아직 말하지 않았을 때 분위기 계산이 나중에 달라지지 않게 한다 |
| 아바타마다 자기 눈 시드: 나 = 대화의 시드, 상대 = 시드 + 4. 접을 때마다 8을 더한다 (첫 메시지가 `at` 없이 오면 파이썬처럼 첫 글의 시드 하나로 둘 다) | `OTHER_SEED` 4, `FOLD_SEED` 8 | 한 시드를 나눠 쓰면 기다리는 두 아바타가 같은 순간에 깜빡이고 눈을 움직인다. 접힌 창마다 같은 리듬이 되풀이되는 것도 막는다 |
| 깜빡임은 도착 순서대로 놓는다. 이미 놓인 깜빡임은 남고 새 줄의 것이 양보하며, 이미 시작한 깜빡임은 건드리지 않는다. 눈을 바꾸는 효과·덮개·윙크는 뒤로 놓인 깜빡임을 지운다 | `BLINK_APART` 0.8초 | 파이썬은 모든 줄의 첫 깜빡임을 먼저 놓아서 뒤의 줄이 앞의 깜빡임을 옮긴다 |
| 이미 놓은 것을 잇는다: 마지막 표정이 가라앉는 방식, 눈 떨림의 크기(그때 알던 분위기), 끝나가는 효과(끝나기 시작하기 전에 도착한 줄만 같은 효과를 이어받는다) | `SETTLED_HOLD` 0.01초, 효과 `max(EFFECT_EASE, EFFECT_EASE/2 + 0.3)` | 파이썬은 나중 줄을 보고 앞을 정하는데, 그 앞은 이미 재생됐다 |
| 첫 표정은 `EASE_IN`(0.45초)을 온전히 들인다. 자리가 모자라면 표정을 줄이지 않고 늦게 들어온다 | `EASE_IN` | 한 프레임 안에 표정이 튀지 않게 한다 |
| 갈아탈 때 섞기: 뼈·모양·투명도·색을 선형으로 섞는다. 두 계획이 같으면 변화가 없다. 손에 든 아이템의 투명도도 섞여서 한 프레임에 나타나거나 사라지지 않는다 | 0.2초(섞는 시간은 0~10초까지 받는다) | 두 계획이 정말 달라지는 순간이 보이지 않게 한다 |
| 갈아탈 때 눈 가리기: 재생을 섞어 갈아탈 때(`playBlended`, `playMotion`의 섞기) 갈아타는 순간의 눈과 섞기가 끝날 때의 새 재생의 눈이 다른 모양이면(`SWAP_EYE_SHAPES`의 파트 하나라도 투명도가 50 이상 차이) 눈 파트·뼈(`SWAP_EYE_PARTS`, `SWAP_EYE_BONES`)는 섞지 않는다. 섞기의 가운데에서 `SWAP_BLINK`(0.3초) 동안 눈꺼풀을 감고(감기 4·감은 채 1·뜨기 4의 비율), 다 감긴 동안 앞 눈에서 새 눈으로 바꾸고, 뜬다. `^ ^`와 평소 눈 사이(`arcs_differ`)는 깜빡이지 않고 섞기의 가운데에서 한 프레임에 바꾼다(눈꺼풀로 가리면 내려온 채 있는 시간이 길었고, `^ ^`를 납작하게 줄였다 평소 눈을 좁혔다 푸는 길도 깜빡임처럼 보였다). 깜빡임으로 가릴 때 새 재생이 다 감긴 뒤 곧(뜨기 시작할 때부터 깜빡임 하나 길이 안에) 스스로 깜빡이면 그 깜빡임이 가장 감긴 프레임까지 감은 채 있고, 그 뒤는 새 재생의 깜빡임으로 뜬다(`blink_hold`: 두 번 연달아 깜빡이지 않게). 판정은 갈아탈 때 한 번 한다(다이얼은 빼고) | 묶음의 `rules`: `SWAP_*`(`acting.py`) | 섞으면 `^ ^`와 평소 눈, 하트와 눈동자가 반씩 겹쳐 보였다. 스튜디오의 「중단」(`chat_interrupt.covered`)도 같은 규칙이다 |
| 중단: `interrupt(now)`는 `now`를 원점으로 접고(강제 접기와 같다: 말하던 줄은 잘리고 분위기·마지막으로 들은 말·최근의 몸짓과 기호·시드를 이어받는다. 마지막 표정은 이어받지 않는다) 아직 시작하지 않은 줄도 치운다. 치운 줄의 번호는 다시 쓰지 않는다. 창에 줄이 없거나, 두 아바타가 쉬고 있고 줄 선 메시지가 없으면 아무것도 바꾸지 않는다 | 섞는 시간 0.4초(`INTERRUPT_BLEND`, 묶음의 `rules`) | 메시지가 올 때의 섞기(0.2초)보다 자세 차이가 크다: 팔을 든 몸짓에서 쉬는 자세까지 간다. 값은 스튜디오 채팅 탭의 「중단」으로 보고 정한다 |
| 입력 한도 | 글 2,000(`TEXT_MAX`), 마지막으로 접은 뒤의 줄 2,000(`LINES_MAX`), 시계 0~10억 초(`CLOCK_MAX`) | 메시지 하나의 계산 시간에 상한을 둔다 |
| 대기: 줄이 끝나고 얼굴이 쉬는 자리로 돌아온 때(`rest_time`)부터 다음 줄이 도착할 때까지, 그리고 계획의 끝까지 각 아바타는 대기 프리셋을 스스로 고른다(스튜디오의 `idle_picks`와 같은 규칙: 1~3초 뒤 첫 동작, 2~5초 쉬고 다음, 최근 다섯은 다시 고르지 않음). 기다리는 동안은 `IDLE_BLINK_EVERY`(1.8~3.6초)마다 깜빡인다. 고르는 순서는 대화를 만들 때의 시드와 기다리기 직전의 줄 번호, 아바타에서 뽑는다 | `IDLE_*`(묶음의 `rules`) | 채팅 앱의 아바타는 대부분의 시간을 기다린다. 숨·깜빡임만으로는 굳어 보였다. 시드에 줄 번호를 쓰므로 다시 계획하거나 접어도 같은 동작이 나온다 |
| 대기 동작 끊기: 줄(메시지·지시)이 도착하면 그때 하던 대기 동작을 끊는다. 한곳을 보고 있었으면 도착 순간부터, 다른 곳으로 옮겨 가는 중이었으면 그곳에 닿은 뒤 0.02초(`CUT_STAY`) 머물고 0.25초(`DIRECT_SHIFT`)에 걸쳐 앞을 본다. 시작한 고개 동작은 끝까지 한다. 도착 뒤에 시작할 동작은 하지 않는다 | `CUT_STAY` 0.02초 | 사용자가 정한 방식(2026-10-15: 「끊고 바로 상대를 봄」). 곡선이 단조 3차라 키를 끼우면 앞 구간의 모양이 바뀌므로, 머무는 구간(기울기 0)에서만 끊어 도착 전의 계획을 그대로 둔다. 표정은 도착 0.05초 뒤부터 들어오므로 시선이 돌아오는 것과 함께 보인다 |
| 지시의 시작: 지시는 `max(앞 줄이 끝난 시각, 도착 시각 + 0.3초)`에 시작한다. 지시를 받은 아바타의 대기는 끊고, 다른 아바타는 계속 기다린다. 다음 줄은 지시가 쉬는 자리로 돌아온 뒤(스튜디오의 `direction_span`의 `next`)에 시작한다 | `Live::direct_margin` = `DIRECT_SHIFT` + `MARGIN_SLACK` | 지시가 놓는 가장 이른 것(효과의 앞당김)이 도착보다 앞서지 않게 한다 |
| 끝까지 유지하는 지시(`"hold": "until released"`, 시선·고개만): 다음 줄이 오거나 `release`를 부를 때까지, 계획의 끝까지 이어진다. 마지막 곳을 계속 본다(`repeat`이면 목록을 되풀이). 다음 줄은 지시를 기다리지 않는다(도착 여유만큼 뒤에 시작). 표정이 있는 지시는 스튜디오처럼 제 길이만큼만 한다 | | 상대가 입력 중일 때 상대를 보는 이벤트. 언제 끝날지 앱만 안다 |
| 접기와 대기: 쉬는 중에 접을 때 각 아바타가 하던 것(대기의 뽑기 상태, 유지하는 지시)을 다음 창으로 넘긴다. 접기 전과 같은 대기 동작이 이어진다. 접기 전에 `CARRY_WITHIN`(1,260초)보다 오래 아무도 계획을 묻지 않은 대화는 넘기지 않고 접는 때부터 새로 기다린다 | `CARRY_WITHIN` = `FOLD_FORCED_AFTER` + `HORIZON` | 대기 중에는 거의 늘 동작 중이라 「가만히 있을 때만 접기」로는 접히지 않았다. 몇 시간 쌓인 대기를 끝까지 뽑으면 메시지 하나에 수 분이 걸렸다 |
| 메시지 합치기: 한꺼번에 표시하는 대화에서, 도착한 메시지와 같은 쪽의 바로 앞 메시지가 무언가를 말하고 아직 아무것도 놓이지 않았으면(`시작 - 시작 여유 + MARGIN_SLACK > 도착`) 둘을 한 줄로 연기한다(글은 줄바꿈으로 잇고, 첫 메시지의 도착 시각). 모델 판정은 모두 문장별 판정이 있을 때만 문장별로 잇고, 섞여 있으면 단어 규칙으로 판정한다. 듣는 쪽 반응은 마지막 메시지의 것. 각 메시지는 자기 번호와 글을 갖고, 시간은 묶음의 것이다(`chars`는 시작할 때 자기 글 전체). 말하는 대로 연기하는 대화(`atOnce` 거짓)는 합치지 않는다 | | 빠른 대화에서 메시지마다 차례를 기다리면 연기가 계속 밀리고, 짧은 메시지마다 표정이 바뀌었다(사용자가 정한 방식, 2026-10-15) |

시각이 원점보다 앞서면(앱 시계가 뒤처졌거나 메시지가 늦게 도착) 원점으로 본다. `plans(now)`는 접을 때만 대화의 상태를 바꾼다.

## 아이폰에서 연기 모델로 판정하기
스튜디오 채팅 탭은 메시지마다 연기 모델(연기 3차, Gemma 4 E2B)에게 문장별 표정·말의 의도·세기·몸짓, 숨긴 감정, 유해 표현 여부를 묻고 그 답으로 연기한다. 같은 일을 아이폰이 한다. 같은 글을 스튜디오(모델을 켠 상태)에 넣었을 때와 같은 연기가 나오게 하는 것이 목표다.

- **모델**: 베이스 `gemma4-e2b-Q6_K-p4-v82k.gguf`(2.09 GB)에 연기 어댑터 `acting-gemma-c3e2-f16.gguf`(48 MB)를 얹는다. 스튜디오도 같은 두 파일을 띄운다. 베이스는 처음 단어 66,429개(`v66k`)에 번역 언어용 15,432개를 더한 것이고, 판정 평가에서 v66k와 판정·연기가 줄마다 같다(`docs/acting-judgment.md`). v66k에 어댑터를 합친 파일 `gemma4-e2b-acting-c3-Q6_K-p4-v66k.gguf`와도 판정이 같다. 앱에서 번역도 돌리기로 했는데, 번역은 어댑터를 끈 베이스로 하므로 베이스를 한 번만 갖도록 둘로 나눴다(합친 파일과 베이스를 따로 가지면 약 4 GB).
- **형식**: v6(`pipeline/chat_classify.py`의 `PROMPT_V6`, `ask_v6`). 한 줄이 `<표정>[,<의도>],<세기>[,<몸짓>][,hold]`이다. 모델이 고른 몸짓 가운데 사람이 어색하다고 평가한 것(`CUE_ALLOW` 밖: 윙크, 깡충. `CUE_SKIP_FACES`: 애정·단호한 얼굴의 가슴에 손, 화난 얼굴의 주먹)은 `none`으로 읽는다. 예전 모델 v5의 형식 v4도 그대로 읽는다(`JudgeFormat.v4`). 듣는 쪽 반응은 두 형식 모두에 없다.
- **앞 대화 정책**: 메시지는 앞 대화와 함께 한 번만 묻는다(2026-10-21부터, 스튜디오도 같다). 예전에는 앞 대화를 보고 확신하지 못한 문장(0.5 미만, `TALK_UNSURE`)이 있으면 메시지를 혼자 한 번 더 묻고(`judgeAloneRequest`), 혼자 읽은 판정이 0.9 이상 확신하고(`ALONE_SURE`) 표정이 멀면 그것을 썼다. 앞 대화가 메시지를 끌고 가는 일("한 번만 더 그러면 진짜 화낼 거야."가 다정한 대화 뒤에 애정으로 읽힘)을 막으려던 것인데, 실제 대화 평가에서 표정을 바꾼 18문장 가운데 맞던 것이 10에서 7이 되고 메시지 5개 중 1개를 두 번 판정해서 기본 흐름에서 뺐다(`docs/acting-judgment.md`). 함수는 그대로 있고 시험도 그대로다.

누가 무엇을 하나:
- **엔진(Rust)**: 메시지와 앞 대화 3개로 모델에게 보낼 요청(지시문, 입력, 문법, 최대 토큰 수, 문장 수)을 만들고(`judgeRequest`), 미리 읽을 앞부분을 주고(`judgeTalkStart`), 혼자 다시 물을 요청을 만들 수 있고(`judgeAloneRequest`, 기본 흐름에서는 쓰지 않음), 모델의 답과 토큰별 확률을 줄의 판정으로 읽는다(`judgeRead`). 세 함수는 두 형식 모두 파이썬과 값을 비교해 검증했고 Swift·Kotlin 바인딩에 있다. 엔진 코어에는 플랫폼 코드가 없어서 모델은 돌리지 않는다.
- **Swift 패키지 `ActingModel`**: llama.cpp로 모델과 어댑터를 읽고 요청에 답을 생성한다. 스튜디오의 서버와 같은 조건으로 돌린다.
- **앱(예제는 `engine/apple/Example`)**: 메시지를 판정 줄에 세우고, 결과에 따라 연기하거나 말지 정하고, 모델이 없을 때의 정책을 정한다.

### 흐름
```swift
import AvatarEngine
import ActingModel

// 앱이 한 번 한다: 모델은 한 번 읽어 계속 쓴다. 읽는 동안 메인 스레드를 막지 않는다.
// baseURL: gemma4-e2b-Q6_K-p4-v82k.gguf, adapterURL: acting-gemma-c3e2-f16.gguf
let model = try await Task.detached { try ActingModel(path: baseURL, adapters: [adapterURL], gpu: true) }.value   // 시뮬레이터는 gpu: false

struct NotActed: Error {}                               // 앱이 정한다: 이 메시지는 연기하지 않는다

// 메시지 하나. earlier: 앞 메시지들(걸러진 것도 넣는다), arrived: 도착한 앱 시계, clock: 지금의 앱 시계를 읽는 함수
func act(text: String, mine: Bool, earlier: [(mine: Bool, text: String)], arrived: Double,
         clock: () -> Double) async throws {
    // SaidBefore.mine은 「지금 판정할 메시지를 보낸 쪽이 한 말인가」다. 「내가 한 말인가」가 아니다.
    // 엔진이 마지막 3개만 쓴다.
    let context = earlier.suffix(3).map { SaidBefore(mine: $0.mine == mine, text: $0.text) }
    var labelsJson: String? = nil                       // nil: 단어 규칙으로 연기
    if let request = try judgeRequest(bundle: bundle, format: .v6, text: text, context: context) {   // nil: 판정할 문장이 없다
        do {
            // 스튜디오의 maxTokens는 분류 줄을 자를 수 있어서, 더 큰 runTokens를 준다. 어댑터 세기는 기본(모두 1)
            let generated = try await model.generate(system: request.system, user: request.user,
                                                     grammar: request.grammar, maxTokens: Int(request.runTokens))
            if !generated.finished { throw NotActed() } // 토큰 예산에서 잘린 답: 마지막 줄(분류)이 빠졌을 수 있다
            let tokens = generated.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
            // 한 번만 묻는다(혼자 다시 묻지 않는다: 위의 앞 대화 정책)
            let judged = try judgeRead(bundle: bundle, format: .v6, text: text, answer: generated.text, tokens: tokens, alone: nil)
            if judged.blocked { return }                // 걸러짐: 연기하지 않는다(judged.category, judged.severity)
            labelsJson = judged.labelsJson              // 판정, 또는 nil(답을 읽지 못함): 단어 규칙
        } catch ActingModelError.requestTooLong, ActingModelError.requestInvalid {
            throw NotActed()                            // 글 때문에 물을 수 없다(너무 길다, NUL 문자): 연기하지 않는다
        } catch is CancellationError {
            throw CancellationError()                   // 앱이 화면을 떠났다: 나중에 다시 판정한다
        } catch let error as ActingModelError {
            if Task.isCancelled { throw CancellationError() }   // 화면을 떠나는 중의 실패는 취소로 본다(돌아오면 다시 판정)
            _ = error                                   // 그 밖의 생성 실패: 단어 규칙으로 연기한다
        }                                               // judgeRead가 던지면 이 함수 밖으로 나간다(연기하지 않는다)
    }
    let now = clock()                                   // 판정이 끝난 뒤의 시계
    let at = max(arrived, now - (chat.startMargin() - 0.1))
    _ = try chat.say(who: mine ? .me : .other, text: text, at: at, labelsJson: labelsJson)
    let plans = try chat.plans(now: now)
    // 이어서 두 엔진에 playBlended(…, blend: 0.2)
}
```
- `judgeRequest`가 `nil`이면(이모지만 있는 글처럼 문장이 없다) 모델에게 묻지 않고 단어 규칙으로 간다. 스튜디오와 같다.
- 요청과 읽기에는 같은 형식을 준다. 앱이 돌리는 모델이 정한다(이 모델은 `.v6`, 예전 v5 모델은 `.v4`).
- 판정 흐름의 단계별 결과와 앱이 할 일(`judgeRequest`, 생성, `judgeRead` 순서):

| 결과 | 뜻 | 앱이 할 일 |
|---|---|---|
| `judgeRequest`가 `nil` | 판정할 문장이 없다 | 단어 규칙으로 연기한다 |
| 생성이 `ActingModelError.requestTooLong` | 요청이 모델의 컨텍스트(4096토큰)에 들어가지 않는다. 글이 아주 길거나(이모지 2,000개는 약 4,000토큰) 앞 대화와 합쳐서 길다 | 연기하지 않는다. 글을 보낸 쪽의 사정이지 모델의 실패가 아니다. 앞 대화에 그 긴 글이 들어 있는 다음 메시지들도 같은 이유로 물을 수 없다 |
| 생성이 `ActingModelError.requestInvalid` | 글이나 앞 대화에 NUL 문자가 있다 | 연기하지 않는다 |
| 생성이 `CancellationError` | 앱이 화면을 떠나 판정을 멈췄다 | 돌아오면 같은 메시지를 처음부터 다시 판정한다 |
| 그 밖의 생성 실패(`ActingModelError`) | 모델을 돌리다 실패했다 | 단어 규칙으로 연기한다(스튜디오가 모델 서버 오류에서 규칙으로 가는 것과 같다). 화면을 떠나는 중에 난 실패는 취소로 보고 다시 판정한다 |
| `Generated.finished == false` | 답이 토큰 예산에서 잘렸다. 마지막 줄(유해 표현 분류)이 빠졌을 수 있다 | 연기하지 않는다. 답을 끝까지 살펴볼 수 없었기 때문이다 |
| `judgeRead`가 `MobileError.Refused`를 던짐 | 앱이 잘못 준 것: 글이 2,000자를 넘거나 읽을 수 없는 태그가 있다, 답이나 토큰이 한도(답 4,096자, 토큰 2,048개)를 넘는다 | 연기하지 않는다. 답을 살펴볼 수 없었기 때문이다. 글이 문제면 입력창에 글을 남기고 메시지를 보여 준다 |
| `blocked == true` | 답에 유해 표현 줄이 있다(`category`, `severity`) | 연기하지 않는다. 목록에는 「가려진 메시지」로 보인다. 다음 메시지의 앞 대화에는 스튜디오처럼 들어간다 |
| `blocked == false`, `labelsJson == nil` | 답을 읽지 못했다 | 단어 규칙으로 연기한다: `say`에 `labelsJson: nil` |
| `labelsJson != nil` | 판정 | 그대로 `say`의 `labelsJson`에 준다 |

단어 규칙으로 가는 경우는 문장이 없는 글, 읽지 못한 답, 숫자가 이상한 답, 그 밖의 생성 실패, 그리고 모델이 없을 때다. 연기하지 않는 경우는 글 때문에 물을 수 없을 때(너무 길다, NUL 문자), 답이 끝나지 않았을 때, `judgeRead`가 던질 때, 걸러질 때다. 한 메시지는 문장 8개까지만 판정하고, 여덟 번째 뒤의 문장은 모델에게 묻지 않는다(파이썬과 같다).

### 스튜디오보다 엄격한 점
- **유해 표현 줄이 있으면 답이 무엇이 되든 메시지를 가린다.** 답에 `c,<분류>,…` 줄(분류가 규칙이 아는 분류이고 `none`이 아닌 것)이 있으면 다른 줄이 깨졌거나 이 줄의 형식이 틀렸어도, 읽을 수 있는 표정 줄이 함께 있어도 `blocked`다. 스튜디오의 파이썬은 이 점에서 덜 엄격하다. 분류 줄의 심각도 자리가 숫자가 아니면 그 줄을 무시하고 표정 줄로 연기하고, 숫자로 읽을 수 없는 문자(위첨자 숫자 등)면 오류가 나서 단어 규칙으로 연기하고, 표정 줄 없이 분류 줄만 있으면 답을 읽지 못한 것으로 보고 단어 규칙으로 연기한다. 어느 쪽이든 스튜디오는 그 메시지를 연기한다. 엔진은 안전한 쪽을 골랐다. 값 비교에 쓴 답 660개 가운데 3개가 이 때문에 파이썬과 달라진다(둘은 표정 줄과 깨진 분류 줄이 함께 있고 하나는 분류 줄만 있다). 대가는 모델이 분류 줄을 이상하게 쓰면 무해한 메시지가 가려지는 것이다.
- **토큰 예산을 스튜디오보다 넉넉히 주고, 끝나지 않은 답은 연기하지 않는다.** 스튜디오는 v5 모델에게 최대 `12 + 8 × 문장 수`토큰만 쓰게 한다(`pipeline/chat_classify.py`. 아래 숫자는 v5 모델의 것이다. v6는 몸짓 자리만큼 `12 + 11 × 문장 수`). 문법이 유해 표현 줄을 맨 끝에 두므로 답이 이보다 길면 그 줄이 잘리고, 잘린 줄이 `c,prof`처럼 중간에서 끊기면 스튜디오도 엔진의 `judgeRead`도 분류를 읽지 못해 유해한 메시지를 연기한다. 모델의 어휘로 센 가장 긴 답은 한 문장에 26토큰(스튜디오의 예산은 20), 여덟 문장에 110토큰(예산 76)이다. 줄별로는 표정 줄이 최대 11토큰, 숨긴 감정 줄 7, 분류 줄 6이다. 모델이 실제로 쓰는 조각으로는 여덟 문장이 끝 토큰까지 117토큰까지 늘 수 있었다. 이 구멍은 토큰을 세어서 찾았고 실제 메시지로 재현하지는 못했다. 기록한 답 60개는 모두 예산에 8토큰 이상 남는다. 엔진은 `JudgeRequest.maxTokens`를 스튜디오의 값 그대로 두고(값 비교용) 모델 실행기에는 더 큰 `runTokens`(= 2 × `maxTokens` + 16, 한 문장 56, 여덟 문장 168)를 주라고 한다. 문법이 답을 스스로 끝내므로 예산 안에서 끝나는 답은 어느 쪽 예산이든 같다. 그래도 예산보다 길면 `Generated.finished`가 `false`가 되고 앱은 그 메시지를 연기하지 않는다.
- 숫자가 이상한 답(확신이 무한대나 NaN, 숫자로 읽을 수 없는 자리)은 판정을 버리고 단어 규칙으로 간다. 메시지가 모델의 숫자 때문에 `say`에서 거절되는 일이 없게 하려는 것이다.

### 연기를 시작하는 시각
판정을 기다려도 도착 시각은 그대로이고, 연기는 판정이 끝난 뒤에 시작한다. 판정이 끝나기 전에는 규칙으로 먼저 시작하지 않는다(표정이 바뀌며 흔들리고, 걸러질 메시지를 연기하게 된다). `say`에 주는 시각은

`at = max(arrived, now − (chat.startMargin() − 0.1))`

이다. `startMargin()`은 엔진이 말하는 시작 여유(1.1초)이고, `now`는 판정이 끝난 뒤에 읽은 앱 시계다(판정 전에 읽은 시계를 쓰면 `at`이 늘 도착 시각이 되어 이 규칙이 아무 일도 하지 않는다). `plans(now:)`에도 같은 시계를 준다. 판정이 1.0초 안에 끝나면 `at`은 도착 시각이고 말은 도착 1.1초 뒤에 시작한다. 모델 없이 연기할 때와 같다. 판정이 더 걸리면 말은 답이 온 뒤 0.1초에 시작하고, 늦어진 만큼은 갈아탈 때 섞는 0.2초가 이어 준다. 느린 기기에서는 판정 시간 가운데 1초를 넘는 만큼 말이 늦어진다. 판정은 메시지가 온 순서대로 하나씩 하고(줄 서기), 앞 메시지를 판정하고 `say`한 뒤에 다음 메시지를 판정한다. 그래서 `at`이 거꾸로 가지 않는다. 메시지가 판정보다 빨리 오면 줄이 밀린다(건너뛰지 않는다). 밀림은 대화의 300초 한도가 받는다.

### 모델이 없을 때
모델 파일이 없거나, 읽는 중이거나, 읽기에 실패했거나, 사용자가 스위치를 껐으면 메시지는 단어 규칙으로 연기하고 **아무것도 걸러 내지 않는다.** 스튜디오가 모델 없이 도는 것과 같다. 이것은 제품 결정이고 소유자가 바꿀 수 있다(모델이 없을 때 모든 메시지를 가리는 방법도 있지만 그러면 모델이 없는 동안 대화가 되지 않는다). 예제는 스위치 아래에 「끄면 유해 표현을 거르지 않음」, 상태줄에 「모델 없음 (유해 표현을 거르지 않음)」이라고 적는다.

### 앱을 떠날 때
앱이 화면을 떠나면(홈 화면으로 나가거나 잠기는 것은 물론, 알림 센터를 내리거나 앱 전환 화면을 보는 것처럼 화면이 비활성이 될 때도) 돌고 있던 판정을 멈추고, 그 메시지를 줄의 맨 앞에 둔 채 돌아오면 처음부터 다시 판정한다. 백그라운드에서는 GPU 일을 할 수 없기 때문이다. 줄에 있는 다른 메시지도 그동안 기다린다. 돌아오면 이 메시지가 뒤의 메시지보다 먼저 연기된다.

### 기기에서 재기 (iOS 예제의 「측정」)
폰에서 판정 시간, 메모리, 발열, 배터리, 그리고 스튜디오와 같은 답을 내는지를 재는 기능이다. 예제 앱의 「모델로 판정」 옆 「측정」 버튼을 누른다(모델을 읽은 뒤 켜진다).

- 하는 일: 스튜디오 서버(베이스에 연기 어댑터를 얹은 것)가 답한 60개 메시지(`engine/fixtures/judge_recorded_v6.json`, 앱 리소스에 들어간다. 예전 v5 모델의 답은 `judge_recorded.json`)를 기록된 요청 그대로 기기 모델에 차례로 묻는다. 토큰 예산은 앱과 같은 `2 × maxTokens + 16`이다. 채팅처럼 한 번만 묻는다(2026-10-21까지는 앞 대화 뒤 확신하지 못한 문장이 있으면 메시지만 다시 묻고 그 시간을 `aloneMs`로 쟀다: 60개 가운데 6개, 아이폰 14 Pro Release에서 한 번에 0.59초). 실행 인자 `-measure`는 모델을 읽은 뒤 「측정」을 저절로 하고 `measure: <요약>`, `measure done`을 찍는다. 채팅이 하듯 앞 대화를 먼저 읽어 두고(`prepare`, 그 시간은 `aheadMs`로 따로) 추측 생성으로 판정한다. `-measure-compare`를 더하면 메시지마다 그 직전에 예전 방식(한 토큰씩, 미리 읽기 없음)으로도 물어 같은 발열에서 두 시간을 견준다(`plainMs`, 요약의 「비교」).
- 남기는 것(`Documents/measure-<시각>.json`): 메시지별 판정 시간(ms), 토큰 수, 끝난 답인지, 답의 글이 스튜디오와 같은지, 엔진이 읽은 결과(라벨, 가림)가 같은지, 토큰 로그 확률의 가장 큰 차이(토큰이 같을 때), 스튜디오 서버가 걸린 시간, 앞 대화를 미리 읽은 시간(`aheadMs`)과 이미 읽혀 있던 프롬프트 토큰 수(`promptKept`), 계산 단계 수(`steps`)와 받아들인 추측 토큰 수(`draftsTaken`), `-measure-compare`면 예전 방식의 시간(`plainMs`, `plainPromptMs`). 전체로는 기기 모델명, iOS 버전, GPU 여부, 시작·끝의 메모리·발열·배터리, 메모리 최대값, 가장 나빴던 발열, 걸린 시간을 남긴다. 화면에는 요약 한 줄이 나온다(평균·중간값·최대 시간, 답 같음 n/60, 라벨 같음 n/60, 메모리 최대, 발열 변화, 앞 대화 미리 읽기 건수와 평균 시간, 받아들인 추측 토큰 수, `-measure-compare`면 예전 방식과의 비교, 배터리 사용).
- 대화 중에는 판정할 때마다 `Documents/acting-log.jsonl`에 한 줄(시각, ms, 토큰 수, 결과 종류, 메모리, 발열, 배터리)을 더한다.
- 어느 파일에도 메시지의 글이나 모델의 답은 들어가지 않는다. 파일 앱(「나의 iPhone」 > AvatarExample)에서 꺼낸다(`UIFileSharingEnabled`).
- 측정하는 동안 채팅의 판정은 기다린다(모델은 한 번에 하나만 돈다).
- 시뮬레이터에서도 돌지만 CPU라 시간과 확률이 기기와 다르다. 결과는 기기에서 본다.

### 모델 실행기(`ActingModel`)
스튜디오가 모델 서버를 띄우는 `studio.sh`의 명령 `llama-server -m <모델> --reasoning off -c 4096 -np 1 -ngl 99`와 같은 조건으로 돈다(어댑터는 `--lora <어댑터>`와 같다).
- 어댑터: `ActingModel(path:adapters:gpu:)`로 읽고, `generate(…, adapterScales:)`로 요청마다 세기를 정한다. `nil`은 모두 1(서버가 요청에 `lora`가 없을 때와 같다), 0은 끈다. 요청마다 기억을 비우므로 앞 요청의 어댑터 계산이 섞이지 않는다. 어댑터 파일이 없으면 `adapterNotFound`, 이 모델의 어댑터가 아니면 `adapterUnreadable`.
- 어댑터 교체: `replaceAdapters(_:_:)`가 베이스와 컨텍스트는 그대로 두고 올린 어댑터 목록을 새 목록으로 바꾼다(`[연기]` → `[반응]`, 빈 목록이면 베이스만). 빠지는 어댑터는 컨텍스트에서 먼저 떼고(`llama_set_adapters_lora`에 빈 목록) `llama_adapter_lora_free`로 푼다. `adapterCount`와 다음 요청의 `adapterScales`는 새 목록을 따른다. 미리 읽어 둔 앞부분과 마지막에 건 세기는 버린다. 어댑터가 바뀌어도 세기 배열은 `[1]` 그대로일 수 있어서, 세기만 비교하면 다른 어댑터로 계산한 앞부분을 이어 쓰게 되기 때문이다. 두 번째 인자 `AdapterSwap`: `.keepShared`(기본)는 새 목록에도 있는 파일을 다시 읽지 않고 둔다(`[연기]` → `[연기, 반응]`이면 반응만 읽음). `.readAll`은 모두 풀고 새 목록을 파일에서 다시 읽는다(어댑터를 하나씩 바꿔 끼우는 앱용. `[연기]` → `[반응]`은 둘이 같다). 파일이 없거나 못 읽으면 `adapterNotFound`·`adapterUnreadable`을 던지고 어댑터 없이 베이스만 남는다(`adapterCount` 0). `adapterCount`는 이제 actor 안의 값이라 `await`로 읽는다. 맥 GPU에서 48 MB 어댑터 하나를 바꾸는 데 평균 0.02초, 최대 0.06초 걸렸다(`testAdaptersAreSwappedOnTheBase`). 아이폰에서는 아직 재지 않았다.
- Gemma 4의 채팅 틀은 llama.cpp의 C 함수가 채우지 못한다(서버는 Jinja로 채운다). 그래서 서버의 `/apply-template`가 주는 그대로 `<|turn>system\n{지시문}<turn|>\n<|turn>user\n{입력}<turn|>\n<|turn>model\n`을 직접 쓴다. Qwen(v5)은 모델의 채팅 틀에 지시문과 입력을 넣고, 답 자리 앞에 빈 생각 블록(`<think>\n\n</think>\n\n`)을 붙인다(`--reasoning off`). 온도 0, 문법으로 답의 모양을 강제, 최대 토큰은 요청이 준 `runTokens`(스튜디오는 `12 + 8 × 문장 수`), 컨텍스트 4096토큰, 레이어 전부를 GPU에(`-ngl 99`).
- **토큰의 로그 확률은 서버가 계산하는 방식 그대로** 계산한다. 서버는 문법을 적용하기 전의 어휘 전체(약 24만 8천 토큰)의 원래 점수에서 단정밀도로 softmax를 구하고, 고른 토큰의 확률에 로그를 취해 `logprobs`로 준다. 문장별 확신은 이 값에서 나온다. 계산 순서까지 같게 했다(서버가 상위 20개를 골라내며 섞는 합의 순서, 프롬프트를 나눠 넣는 경계).
- `generate`는 한 번에 하나씩만 돈다(actor). 취소하면 `CancellationError`. 오류(`ActingModelError`)에는 요청이나 답의 글이 들어가지 않는다. 결과의 `finished`는 답이 끝났는지 알려 준다: 모델이 끝 토큰으로 끝냈거나 `maxTokens`에서 멈춘 자리에 문법이 더 허용하는 것이 없으면 `true`이고, 예산에서 잘려 문법이 더 이을 수 있으면(분류 줄이 올 수 있는 자리 등) `false`다. `maxTokens`가 커도 더 작은 예산 안에서 끝나는 답은 달라지지 않는다.
- **llama.cpp는 스튜디오 서버의 커밋에 고정한다.** 스튜디오의 서버는 Homebrew의 llama.cpp(빌드 10809, 커밋 `5266f24da`)다. 커밋이 다르면 같은 모델·같은 요청에서도 토큰 확률이 소수 셋째 자리에서 달라지고(이전 실험의 커밋 `36a7391`로는 최대 8.26e-3), 같은 커밋이면 맥의 GPU에서 기록한 v5 모델의 답 60개와 비트까지 같다. Gemma 베이스 + 어댑터는 같은 커밋에서 답 60개의 글과 토큰이 모두 같고, 토큰 로그 확률은 최대 3.2e-3, 문장별 확신은 최대 1.7e-3 다르다. 프롬프트를 한 번에 넣거나 서버의 스레드 수(10)로 맞춰도 같아서 원인은 찾지 못했다. 시험은 이 모델의 토큰 확률을 5e-3까지 본다. `engine/scripts/build-llama-apple.sh`의 `STUDIO_LLAMA_COMMIT`이 그 커밋이다.
- **스튜디오의 서버를 올렸을 때**: ① `tools/record_judge.py --format v6`(예전 v5 모델은 옵션 없이)로 답을 다시 기록한다(모델 파일과 `llama-server`가 필요하다. 기록의 `server.version`에 서버 버전이 적힌다). ② `build-llama-apple.sh`의 `STUDIO_LLAMA_COMMIT`을 그 커밋으로 바꾸고 `engine/apple/ActingModel/llama.xcframework`를 지운 뒤 스크립트를 다시 돌린다. ③ `cd engine/apple/ActingModel && swift test`가 기록의 서버 버전과 프레임워크 커밋을 비교한다. 다르면 `NOT THE STUDIO'S llama.cpp`라고 출력하고 토큰 확률 검사를 건너뛴다(문장별 확신 0.02만 본다). 기록을 바꾸면 `engine/scripts/fixtures.sh`도 다시 돌려 엔진의 기준을 새로 만든다.
- 최소 시스템은 iOS 16.4, macOS 13.3(llama.cpp의 xcframework가 그렇다). 예제 앱의 배포 대상도 iOS 16.4다.

만들기와 모델 파일:
- `engine/scripts/build-llama-apple.sh`: 고정한 커밋 하나를 GitHub에서 내려받아(처음 한 번, 네트워크 필요) `engine/build/llama.cpp`에 두고 llama.cpp의 `build-xcframework.sh`로 iOS 기기·iOS 시뮬레이터·macOS용 `engine/apple/ActingModel/llama.xcframework`를 만든다(git, cmake, Xcode 필요, 세 조각에 약 2분 40초). 이미 있으면 아무것도 하지 않는다. 프레임워크는 커밋하지 않는다. 시뮬레이터 조각은 arm64만으로 만든다(llama.cpp 스크립트의 시뮬레이터 두 줄을 고쳐서 빌드한다. 이유는 「모델로 판정하는 시간과 크기」). 그래서 인텔 맥의 시뮬레이터에서는 이 프레임워크를 링크할 수 없다. 예전 스크립트가 만든 프레임워크(시뮬레이터 조각이 arm64 + x86_64)가 있으면 다시 만든다.
- 모델 파일은 두 개다. 베이스 `gemma4-e2b-Q6_K-p4-v82k.gguf`(2,092,592,608바이트)와 어댑터 `acting-gemma-c3e2-f16.gguf`(48 MB). 이 저장소에는 모델 파일이 없다. 앱과 스튜디오가 쓰는 모델은 tokki-models의 `output/`에 Git LFS로 모여 있고(`output/README.md`), 예제와 Swift 테스트는 `MODEL_PATH`(저장소의 `.env.local` 또는 환경 변수, 비우면 이 저장소 옆의 `../tokki-models`)의 `output/`을 읽는다. tokki-models에서 `git lfs pull`을 하지 않으면 각 파일은 130바이트 남짓한 포인터 파일일 뿐이다. 심볼릭 링크는 예제의 빌드 후 스크립트가 따라가지 않으니 진짜 파일 경로를 쓴다. 패키지는 파일 주소를 받을 뿐 내려받지 않는다.
- 예제는 빌드할 때 두 파일이 모두 있으면 앱에 넣고(빌드 후 스크립트가 복사한다), 하나라도 없으면 모델 없이 빌드해 단어 규칙으로 돈다. 파일이 1 MB보다 작으면(LFS 포인터) 넣지 않고 tokki-models에서 `git lfs pull`을 하라는 메시지를 낸다. 파일마다 `ACTING_BASE_FILE`, `ACTING_ADAPTER_FILE`로 바꿀 수 있다(환경 변수 또는 `.env.local`, 환경 변수가 먼저. `ACTING_BASE_FILE=/nonexistent xcodebuild …`는 모델 없는 앱을 만든다). 복사할 때 수정 시각을 보존하고, 같은 크기·시각의 파일이 이미 앱에 있으면 `… already bundled`라고 하고 다시 복사하지 않아서 기기에 2 GB를 매번 다시 보내지 않는다. 예전 v5 모델 파일이 앱에 남아 있으면 지운다.
- 아이폰용으로 빌드할 때 순서: tokki-models에서 `git lfs pull`, `engine/scripts/build-llama-apple.sh`, `engine/scripts/build-ios.sh`, `cd engine/apple/Example && xcodegen generate`, Xcode에서 타깃의 서명 팀을 고른 뒤 실행.
- `tools/record_judge.py`로 v5 모델의 답을 다시 기록하면 같은 60개가 되지 않을 수 있다. 메시지 중 21개는 이전 폰 실험의 `build/spike-model-ios/cases.json`에서 오는데 그 파일은 저장소에 없고, 없으면 다른 60개가 뽑힌다. `--format v6`는 v5 기록의 60개를 그대로 묻는다. 서버는 `LLAMA_SERVER` 환경 변수나 `PATH`에서만 찾는다.
- `cd engine/apple/ActingModel && swift test`는 모델 파일이 있어야 돈다. v5 모델은 `ACTING_MODEL_FILE`, Gemma 베이스와 어댑터는 `ACTING_BASE_FILE`·`ACTING_ADAPTER_FILE`, 교체 시험의 반응 이모지 어댑터는 `ACTING_REACTION_FILE`로 경로를 줄 수 있다(환경 변수 또는 저장소의 `.env.local`. 없으면 `MODEL_PATH`의 `output/`, `MODEL_PATH`도 없으면 저장소 옆 `../tokki-models/output/`). 없으면 그 모델이 필요한 시험은 건너뛰고 그렇게 알린다.

## 규칙이 앱에 들어가는 방법
- **로직은 Rust 코드**로 엔진에 컴파일된다: 얼굴 규칙(`face.rs`), 곡선(`curves.rs`), 계획 읽기(`performance.rs`), 몸·클립(`body.rs`), 글 읽기(`text.rs`, `feeling.rs`, `mood.rs`), 입 모양(`mouth.rs`), 연기자(`actor/`), 대화(`chat.rs`).
- **값은 묶음의 `shared.json`** 에 들어 있다. `face`에는 감정 표정과 상수, `acting`에는 몸짓·기호·효과 클립(30 fps), 몸의 상수, 모션 타입별로 빼는 뼈, 관절 범위가 있다. `rules`(형식 버전 3)에는 연기자의 상수 전부, 단어 목록, 레시피·말투·입 모양 표가 있다.
- 파이썬에서 값만 고치면 다시 내보내기만 하면 된다. 로직을 고치면 Rust도 같이 고쳐야 한다.

### 파이썬의 연기 규칙을 고친 뒤
1. `engine/scripts/fixtures.sh`로 묶음과 기준을 다시 만든다. 이때 기준이 읽은 파이썬·카탈로그 파일 135개의 해시가 `engine/fixtures/out/sources.json`에 적힌다. 1번을 건너뛰고 `cargo test`를 돌리면 `the_references_are_not_older_than_their_sources`가 바뀐 파일 이름과 돌릴 명령을 알려 주며 실패한다.
2. `cd engine && cargo test`를 돌린다.
3. 값 비교 시험이 어긋난 대화·계층·채널·키(또는 샘플·프레임·부분)를 알려 준다. 그 자리를 Rust에서 고친다. 허용 오차를 늘려서 통과시키지 않는다.

무엇을 고쳤는지에 따라:
- **값(상수·단어 목록·표)**: 값은 묶음 `shared.json`의 `rules`로 나가므로 1번으로 다시 내보내면 끝이다. `tests/test_engine_bundle.py`가 「연기자가 읽는 `acting.py`의 대문자 상수가 모두 `rules`에 있다」를 확인한다(`test_every_constant_the_actor_reads_is_in_the_rules`).
- **로직**: Rust에서 고친다. 어긋난 대화의 아이디, 계층, 채널, 몇 번째 키인지가 시험 메시지에 나오고(예: `layer mouth, channel mouth_open, key 7`), 문장·입 모양·분위기 같은 중간 단계는 단계별 시험(`planner_sentences`, `planner_mouths`)이 어느 글에서 갈라졌는지 알려 준다.
- **정규식 판정**: 정규식 엔진은 넣지 않고 같은 판정을 Rust 함수로 손으로 썼다(`TAG`, `KEYWORD_GUARDS`, `LAUGH_RUN`, `LINK`, `NOT_AN_END`, `LOVE_END`). 패턴 글은 `rules._patterns`로 나간다. 파이썬에서 패턴을 고치면 Rust 시험 `each_regex_is_written_from_the_text_the_actor_has`가 어느 함수가 낡았는지 알려 준다. 정규식을 새로 더하거나 빼도 같은 시험이 실패한다. 함수 안쪽의 짧은 패턴(`text::pieces`, `body_and_end`, `has_word`, `first_word`)은 `_patterns`에 없고 시험 글 모음(`texts.json`)으로만 지킨다.
- **글자 종류 표**: 파이썬의 `\w`·`\d`·`\s`·`isalpha`·`lower()`는 파이썬의 유니코드(3.12는 15.0)를 따르고 Rust 표준 라이브러리는 툴체인의 유니코드(지금 17.0)를 따른다. 그래서 `text.rs`에 차이를 메우는 표(`SPACES`, `DIGITS`, `NOT_WORD`, `LETTER_NUMBERS`, `LOWER_LATER`)가 있다. Rust 툴체인이나 파이썬을 올린 뒤 `every_code_point_is_classed_as_python_classes_it` 또는 `a_character_is_lowered_as_python_lowers_it`가 실패하면, 실패 메시지에 붙여 넣을 표가 나온다. 그 표로 `text.rs`의 해당 상수를 바꾼다.
- **레시피 파일(`catalog/recipes.json`)에 새 키**: Rust의 레시피 타입(`rules.rs`의 `RecipeParts`)이 모르는 키를 거절한다(`deny_unknown_fields`). 키를 더하면 묶음이 읽히지 않으므로 Rust 타입을 같이 고친다.
- **수 계산**: 파이썬 3.12의 `sum()`은 보정 합이라서 `pynum.rs`의 `py_sum`이 같은 방식으로 합한다. 다른 버전의 파이썬으로 바꾸면 `round_sum_and_float_are_pythons`가 알려 준다.
- 어떤 경우에도 허용 오차(시각·값 1e-9)를 늘리거나 사례를 빼서 통과시키지 않는다.

### 묶음 형식 버전 2
채널 반응표(`tables.keys`)가 `shared.json`에서 빠졌다. 엔진은 형식 버전 1 묶음을 받으면 오류를 낸다. 연기 계획 자체의 형식 버전은 1이다(묶음과 따로다).

### 묶음 형식 버전 4
`motions/<이름>.json`(정해진 모션의 클립)과 manifest의 `motions`(`{이름: {file, sha256, frames, source}}`)가 더해졌다. `source`는 코드 모션이면 `"code"`, 디자이너가 모션 탭에서 릴리즈에 넣은 디자이너 모션이면 `"user"`다(이름이 `u_`로 시작, 새 그림이 없는 것만: 4단계). 엔진은 둘을 똑같이 재생한다. 시험 묶음에는 `tests/fixtures/user_motions/`의 `u_fixture_hungry` 하나가 들어간다. `shared.json`·`items/`·`catalog.json`은 버전 3과 바이트까지 같다. 모션 파일은 `{name, fps: 30, frames, faceSpan, types: {모션 타입: 클립 번호}, clips: [{bones, morphs, opacity, tints}]}`이고, 내용이 같은 모션 타입은 클립 하나를 나눠 쓴다. 뼈 값은 `[tx, ty, rot, sx, sy]`, 소수 5자리다. 엔진은 버전 3과 4를 읽는다(`OLDEST_FORMAT = 3`, 버전 3 묶음은 모션 없이). manifest에 적힌 모션 파일이 없으면 그 모션만 빠지고, 깨졌거나 길이가 틀리면 형식 오류다.

manifest의 얼굴 아이템(`faceitem` 슬롯)에는 `coversEyes`(눈을 가리는지: `catalog_rig.covers_eyes`, `catalog/fixes.json`이 덮어씀)가 있고, `faceFade`(`{"slot", "eyeCover": {opacity, frames}, "faceItem": {...}}`, `fragments.EYE_COVER_FADE`·`FACE_ITEM_FADE`)가 흐림을 정한다. `faceFade`가 없는 묶음(1단계에서 만든 형식 4)은 흐림 없이 재생한다.

3단계에서 헤어 칸이 더해졌다(형식 버전은 4 그대로, 기존 파일은 바이트까지 같다).
- `hair/<아이템>.json`: `{item, layers, bones, chains}`. `layers`는 휘는 레이어를 나눠 그린 스킨 레이어(그 아이템의 레이어를 대신한다), `bones`는 레이어마다 `<레이어>_mid`·`<레이어>_tip` 뼈, `chains`는 `[{layer, part: "front"|"back", base, span: {root, bottom, x, hang}}]`(늘어진 곳의 위·아래·가운데와 길이).
- manifest의 `hair`(`{아이템: {file, sha256}}`), `hairSettings`(`{아이템: {front, back: {follow, wind}}}`, `hair_motion.settings_for`), `hairRules`(스프링 상수 15개, 파이썬 이름 그대로).
- 모션 파일의 `headChain`: `{뼈: [[tx, ty, rot, sx, sy]]}`, 고개 사슬(`root`, `head`, `back_hair`)의 값을 스프링이 읽는 시각(1/4프레임마다, 앞뒤로 한 프레임 더: 길이 4 × 프레임 + 5)마다 소수 7자리로. 5자리면 스프링의 2차 차분이 끝을 1e-3 px쯤 흔들어서 7자리로 했다.
엔진은 `hair/` 파일, `hairSettings`, `hairRules`가 모두 있을 때만 헤어를 휜다. 없는 헤어는 그려진 대로 선다. `headChain` 길이가 틀리면 묶음을 거절한다.

호환 규칙: 칸은 더하기만 한다. 칸을 지우거나 뜻을 바꾸면 형식 버전을 올리고, 엔진이 읽는 가장 오래된 버전(`OLDEST_FORMAT`)을 그때 정한다.

### 묶음 형식 버전 3
`shared.json`에 연기 규칙의 데이터(`rules`)가 들어간다. 엔진은 `rules`가 없거나 깨졌거나 이름이 얼굴·연기 데이터에 없으면 형식 오류를 내고, 형식 버전 2 묶음은 받지 않는다. 한 묶음에서 만든 엔진들은 묶음의 공통 데이터(`Arc<Shared>`)를 복사하지 않고 나눠 쓴다.

## 시험
파이썬과 값을 비교하는 것이 중심이다. 값이 같으면 그림은 기존 그리기 코드가 맡는다. 비교 기준 파일은 `engine/scripts/fixtures.sh`가 `engine/fixtures/out/`에 만든다(커밋하지 않는다). 파이썬이 만든 계획(`engine/fixtures/out/performances/`)은 연기 재생 시험(`acting.rs`, `acting_render.rs`)이 읽고, 기기에서 만든 계획과 같은지 비교하는 쪽에도 쓴다.

### 기준 대화
| 묶음 | 대화 수 | 내용 |
|---|---|---|
| 샘플 | 32 | `catalog/chat_samples.json` 16개 × 「한꺼번에 표시」 켬·끔 |
| 규칙 | 93 | 몸짓 태그, 방향 태그, 기호 12종, 감정 전부 × 세기, 효과, 질문, 웃음, 메롱·윙크, 강조, 「괜찮아」 뒤 속마음, 이모지만, 감사·사과, 반응, 말 빠르기 |
| 말뭉치 | 300 | `training/data` 대화 |
| 모델 판정(`v4`) | 300 | 판정(표정·의도·세기·확신)이 붙은 대화. 세 번째마다 `fp`가 있다 |
| 경계 | 11 | 한 줄, 같은 사람, 긴 메시지, 빈 글, 이모지만, 태그만, 기호만, 다국어, 줄이 없는 대화 |
| 혼자 말하기(`solo`) | 436 | 샘플·규칙·경계·말뭉치·판정 대화에서 뽑은, 말하는 쪽 아바타 한 명만의 계획 |

대화는 모두 1,172개(두 아바타의 대화 736개와 혼자 말하기 436개)고, 대화마다 파일이 하나 있다(색인 파일 `index.json`이 따로 있다). `planner/` 폴더는 약 79 MB다. `fixtures.sh`는 이 기준을 더하기 전 약 10.7초, 지금 약 28초다.

### 파이썬과 값 비교
| 무엇 | 비교한 양 | 가장 큰 차이 |
|---|---|---|
| 얼굴 규칙 | 채널 조합 400개 | 소수 셋째 자리까지 같음 |
| 곡선 | 26개 트랙, 8,126개 점 | 5e-10 |
| 계획 → 채널 값 | 5,060프레임, 429,094개 값 | 5e-7 (기준 값의 반올림) |
| 계획 → 리그 제어값 | 14,076프레임, 파일 38개, 모션 타입 여섯 모두(human 5,060, suit 2,414, tub 2,414, animal 1,396, cat 1,396, legfix 1,396) | 소수 셋째 자리까지 같음 |
| 난수 | 시드 40개, 36,000번 뽑기 | 비트까지 같음 |
| 글자 종류 | 코드 포인트 1,112,064개 전부 × 4가지 분류, 소문자 변환 | 같음 |
| 수 처리 | 반올림 1,704, 합 212, 자릿수 고정 서식 1,008, 키 시각 634 | 같음 |
| 글 규칙(링크·웃음 등) | 글 3,523개 | 같음 |
| 문장 나누기·감정 고르기 | 글 8,154개(판정이 붙은 것 4,644), 문장 12,635개 | 0 |
| 한 줄의 분위기·줄이기·예산 | 대화 1,176개, 줄 7,669개, 문장 12,005개 | 0 |
| 입 모양 | 글 900개, 음절 6,234개, 박자 3,223개 | 1e-12 안에서 같음 |
| 줄 하나의 말하는 시간 | 441줄(대화 135개), 문장 끝 696, 글자 시각 5,643 | 같음 |
| 말하는 쪽의 계획 | 대화 436개, 줄 2,694, 키 417,080, 펄스 26,629 | 0 |
| 두 아바타의 계획 | 대화 736개(계획 1,472개), 키 989,520, 펄스 69,572 | 0 |
| 그림(기기에서 만든 계획) | 고른 순간 63개 | 가장 나쁜 것이 0.127% 픽셀 (기준 0.3%) |
| 그림(파이썬이 만든 계획) | 같은 고른 순간 63개 | 가장 나쁜 것이 0.127% 픽셀 (기준 0.3%) |
| 웹(wasm)과 맥의 그림 | 자세 14개 + 연기 순간 63개 | 0 (같음) |
| 웹(wasm)과 맥의 계획 | 도착 시각 없이 `now = 0`에서 계획한 대화 33개(샘플 3, 규칙·말뭉치·판정 각 10), 계획 66개, 숫자 137,492개 | 비트까지 같음(다른 것 0개), 구조도 같음. 도착 시각이 있는 대화나 다른 `now`로는 비교하지 않았다 |

비교는 시각·값 1e-9, 구조(층·채널·키 수와 순서·몸짓·기호·효과·줄)는 정확히 같아야 한다는 기준이다. 한쪽에만 있는 것은 실패다. 비교 함수 자체도 계획을 17곳에서 하나씩 바꿔 보고 그 자리를 알아내는지 시험한다. 계획 비교의 가장 큰 차이는 0이다(허용 오차를 쓰지 않았다).

파이썬이 만든 계획을 재생하는 시험은 샘플 대화 일곱 개를 쓴다: 인사·축하와 신남·걱정과 위로·장난·짧은 반응이 연달아·효과(하트 눈·눈물·침)의 여섯, 그리고 「프레임 경계」(`boundary`). 앞의 여섯은 `catalog/chat_samples.json`의 대화 가운데 모션 종류별로 고른 것(효과 대화는 파이프라인이 따로 만든 것)이고, `boundary`는 시험에만 쓴다. 몸짓 마크 하나가 1.1500000000000001초(34.5프레임)에서 시작해서, 계획의 숫자를 한 자리라도 틀리게 읽으면 클립이 한 프레임 일찍 시작한다. 그래서 엔진은 숫자를 정확히 읽는다(`serde_json`의 `float_roundtrip`).

### 이어 붙이기의 성질 (파이썬에 기준이 없다)
- **도착 시각이 없으면 파이썬과 같다.** 도착 시각 없이 준 기준 대화(작은 묶음은 전부, 말뭉치·판정 묶음은 3분의 1) 가운데 두 사람이 모두 말한 대화에서 `Chat`의 두 계획이 `perform_chat`의 계획과 JSON까지 같다. 비교한 것은 끝을 미루지 않은 계획이다. 한 사람만 말한 대화는 말한 쪽의 계획이 같다. 듣는 쪽은 처음 시험한 3개에서 차이가 없었다. 다만 `Chat`은 참가자를 나와 상대 둘로 고정하므로, 한 사람만 말하는 대화는 원리상 스튜디오와 다를 수 있다. 줄이 없는 빈 대화는 실제로 다르다(상대 아바타가 자기 눈 시드를 쓰기 때문이다).
- **붙인 메시지가 앞을 바꾸지 않는다(이어 붙이기).** 메시지를 하나 붙여 다시 계획해도 그 메시지의 도착 시각 이전 프레임은 모두 같은 제어값이다(1e-6). 기본 시험(`cargo test`)은 샘플 16개의 모든 프레임에서 90번, 다른 대화 24개에서 189번 붙인다. 오래 걸리는 시험(`cargo test --release -p avatar-engine --test chat -- --ignored --skip how_long`, 약 189초)은 대화 160개에서 이어 붙이기 1,116번, 도착 시각 이전 프레임 4,734,648개를 모션 타입 human·tub·suit으로 모두 비교하고, 한 줄 둘레의 모든 순간에 붙인 2,820번(0.04초 간격, 프레임 754,256개)도 비교한다.
- **40초 안에 다시 계획해도 바뀌지 않는다.** 3·20·40초 뒤에 다시 계획한 72쌍이 나중에 부른 `plans`의 `now` 이전 58,338프레임에서 같다.
- **갈아탈 때 튀지 않는다.** 말하는 중·쉬는 중·깜빡이는 중·두 계획이 갈라지기 직전에 갈아탄 32번(두 번째 갈아타기 포함)에서 프레임 사이의 변화가 두 계획이 스스로 바뀌는 크기를 넘지 않고, 섞는 동안 모든 제어값이 두 계획 사이에 있다. 섞지 않고 그냥 `play`하면 이 시험이 실패한다. 손에 든 아이템의 투명도가 섞는 동안 이어지는지도 시험한다.
- **긴 대화 접기.** 15분 동안 30초마다 메시지를 보낸 대화가 20번째 메시지(도착 601.0초)에서 한 번 접히고, 접히는 프레임의 차이는 1.38 px, 0.80°, 크기 0.0048, 모양 0.044(허용 3 px, 1°, 0.02, 0.15)다. 접은 뒤 보낸 메시지는 접지 않았을 때와 같은 키를 낸다.
- **밀림 거절·한도·잘못된 입력.** 거절한 뒤 대화가 그대로이고 오류 메시지에 쓴 글이 들어가지 않는다. 오류 종류(`Refused` / `Engine`)도 시험한다. 강제 접기에서 걸린 메시지는 접고 난 뒤 남은 줄로 밀림을 잰다.
- **오래된 기준을 알아챈다.** 기준 파일을 만든 뒤 파이썬 소스가 바뀌었으면 기본 시험 `the_references_are_not_older_than_their_sources`가 실패한다.

### 모델 판정의 검증
**엔진을 파이썬과 비교** (모델 없이, `cd engine && cargo test`의 `judge` 시험. 글은 정확히, 숫자는 1e-12, 판정으로 만든 계획은 1e-9):
| 무엇 | 비교한 양 | 결과 |
|---|---|---|
| 요청(지시문·입력·문법·최대 토큰·문장 수) | 메시지 440개(문장 없는 12개 포함, 앞 대화가 있는 322개, 8문장에서 잘린 4개) | 모두 같음 |
| 모델 실행기용 예산 `runTokens` | 문장 수 1~8 모두 `2 × maxTokens + 16`이고 `12 × 문장 수 + 16` 이상. `maxTokens`는 파이썬의 값 그대로 | 시험이 확인 |
| 답 읽기 | 답 660개: 읽은 것 605, 읽지 못한 것 21, 유해 표현으로 가린 것 31, 파이썬이 오류를 내는 것 3(위첨자 숫자). 숨긴 감정이 있는 50, 이모지 박자 14, 확신이 0.5 아래 129·이상 505, 0.5의 ±0.0001 안 9 | 모두 같음(0.4995/0.5005 경계도 같다) |
| 깨진 답 | 글 6개 × 조각 나눔 × 로그 확률 값(무한대·NaN 포함)의 조합 70,920개 | 패닉 없음 |
| 대화 끝까지 | 대화 20개(메시지 166개: 연기 161, 가린 것 5; 단어 규칙으로 간 4)의 판정으로 만든 두 아바타의 계획 40개, 키 37,705개 | 파이썬의 `to_line` → `perform`과 1e-9 안에서 같음 |
| 실제 모델의 답 60개(`engine/fixtures/judge_recorded.json`) | 요청 60개(파이썬의 요청, 기록한 요청, 엔진의 요청 셋이 모두 같다), 판정(표정 줄 109개, 확신이 0.5 아래 9, 숨긴 감정 1, 가린 것 3) | 모두 같음 |

바인딩에서 읽은 답 660개 가운데 3개(분류 줄이 깨진 것)는 분류 줄이 있으면 형식이 깨졌어도 가리는 엔진의 규칙 때문에 파이썬과 달리 가려진다.

**실제 모델의 답 60개 기록.** `tools/record_judge.py`가 스튜디오가 모델을 띄우는 것과 같은 명령으로 서버를 띄워 메시지 60개(샘플 대화의 29개, 이전 폰 실험의 메시지 10개, 유해 표현 3개, 학습 대화의 18개. 샘플 대화의 29개 가운데 11개는 폰 실험의 메시지이기도 하다)의 답·토큰·로그 확률을 기록한다. 평소 시험은 기록만 읽으므로 모델이 필요 없다. 서버는 메시지마다 평균 0.148초, 최대 0.253초가 걸렸다(맥, 서버의 호출 쪽 시간). 세 번 돌려 답과 로그 확률이 모두 같았다.

**Swift 패키지를 기록과 비교** (맥의 GPU, `swift test`, 모델 파일 필요, 시험 10개 통과, 약 154초):
| 비교 | 결과 |
|---|---|
| 답 글과 토큰 조각(마지막 빈 끝 토큰 포함) | 60개 모두 같음 |
| 토큰 634개의 로그 확률 | 가장 큰 차이 0.0(모두 비트까지 같음) |
| 문장별 확신 | 가장 큰 차이 0.0, 0.5의 반대쪽으로 간 문장 없음 |
| 앞 요청을 나중에 다시, 글 앞뒤에 공백을 붙여서 | 비트까지 같은 로그 확률 |
| 취소 뒤, 오류 뒤, 최대 토큰에서 잘린 답 | 이어서 낸 답이 기록과 같음, 잘린 답은 정확히 그 수의 토큰이고 `finished`가 `false` |
| 기록한 답마다 자기 예산으로 | 모두 `finished` |
| 예산을 `2 × 최대 + 16`으로 키워서(요청 6개: 처음 3개와 유해 표현 3개) | 같은 요청의 답과 로그 확률이 같고, 유해 표현 줄도 남음 |
| 문법이 허용하는 가장 긴 답 | 표정 줄 11토큰, 숨긴 감정 줄 7, 분류 줄 6, 한 문장 26, 여덟 문장 110(모델이 쓰는 조각으로 116, 끝 토큰까지 117). 시험이 이 숫자를 찍는다(맥 GPU와 시뮬레이터 CPU가 같다) |

프레임워크의 llama.cpp 커밋이 기록한 서버와 같은 `5266f24`일 때의 결과다. 다른 커밋(이전 실험의 `36a7391`)은 같은 모델에서 토큰 확률이 최대 8.26e-3 달랐고(문장 확신은 5.69e-3), 어느 문장도 0.5의 반대쪽으로 가지 않았다.

**GPU가 없을 때(CPU)는 같다고 보장하지 않는다.** llama.cpp의 xcframework 빌드가 CPU에서 쓰는 계산이 서버와 달라서다. 시험은 CPU의 답을 모양(문장 수만큼의 줄, 표정 이름, 유한한 확률), 같은 요청에 같은 답, 기록과 갈라지는 자리가 기록에서도 확신이 낮은(0.75 아래) 토큰인지로만 본다. 맥 CPU에서 21개 중 21개의 답 글이 기록과 같았고 확률은 최대 0.134, 확신은 최대 0.066 달랐으며 한 문장이 0.5의 반대쪽으로 갔다(0.4753 → 0.5145). iPhone 16 시뮬레이터(iOS 18.0)에서는 21개 중 20개가 같았고(한 답은 기록에서 확신이 낮았던 자리에서 다른 단계 숫자를 골랐다) 두 문장이 반대쪽으로 갔다(0.5327 → 0.4816, 0.4753 → 0.5089). 시뮬레이터 조각을 arm64만으로 만든 뒤(NEON 계산, iPhone 18 Pro 시뮬레이터, iOS 27.0)에도 21개 중 20개가 같았고(다른 한 답이 기록의 확신 0.515인 자리에서 갈라졌다) 확률은 최대 0.076, 확신은 최대 0.063 달랐으며 한 문장이 반대쪽으로 갔다(0.4753 → 0.5026). 시뮬레이터에서는 기록과의 비교를 건너뛰고 그렇게 알린다.

**iOS 예제 시뮬레이터 실행** (iPhone 15 Pro, iOS 17.5, CPU): `-autodemo`로 샘플 메시지 4개를 모델이 판정해 모두 연기하고, 유해 표현 샘플은 `blocked sexual`로 가려져 연기되지 않았다. 시작할 때 `context ok`가 찍힌다(앞 대화의 `mine`을 보낸 쪽 기준으로 만드는 함수를 나와 상대 두 쪽으로 자체 점검한 것). 시험용 인자 `-inject-unfinished`, `-inject-too-long`을 주면 두 번째로 묻는 판정이 끝나지 않은 답, 너무 긴 요청으로 실패한 것처럼 처리되어 `judge 0 ms (error unfinished)`, `judge 0 ms (error too long)`이 찍히고 그 메시지는 연기되지 않으며 뒤의 메시지는 정상으로 연기된다. 화면을 떠났다 돌아오는 실행에서는 `judge paused (background)`, `judge resumed`가 찍히고 멈춘 메시지가 뒤의 메시지보다 먼저 연기됐다. 모델이 없는 빌드와 `-autodemo-rules`는 단어 규칙으로 돈다. 정상 실행에 오류 줄은 없었다. 시뮬레이터는 흐름만 증명한다.

### 시험 돌리기
- 모델 판정: `cd engine && cargo test`(엔진과 바인딩, 모델 없이), `cd engine/apple/ActingModel && swift test`(모델 파일이 있어야 하고 맥의 GPU에서 「Swift 패키지를 기록과 비교」의 표가 나온다), 예제는 실행 인자 `-autodemo`, `-autodemo-rules`로 돌린다. 시뮬레이터에서 `xcodebuild test`를 스크립트로 돌릴 때는 `-collect-test-diagnostics never`를 준다.
- `cd engine && cargo test`: 기본 시험 전부(이미 빌드한 상태에서 약 1분 37초, 처음 빌드 시간은 빼고 `time`으로 잰 값이고, 그 가운데 `chat` 시험 파일은 디버그 빌드에서 약 32초). 오래 걸리는 것은 `#[ignore]`로 빠져 있다: `cargo test --release -p avatar-engine --test chat -- --ignored --skip how_long`(이어 붙이기를 모든 프레임에서 확인, 약 189초), `--test planner_plans -- --ignored --nocapture`와 `--test chat -- --ignored how_long --nocapture`(시간 재기), `--test whole -- --ignored --nocapture`(전체 묶음).
- `.venv/bin/python -m pytest tests/test_engine_bundle.py`: 묶음 내보내기와 기준 파일(파이썬 쪽).
- `engine/scripts/build-web.sh` 뒤 `node engine/web/test/parity.mjs`: 웹이 맥과 같은 자세·연기 순간·계획을 내는지. 맥의 기준(`engine/fixtures/out/native/`)은 `cargo test`가 쓰니 `cargo test`를 먼저 돌린다.
- `node engine/web/test/example_smoke.mjs`: 웹 예제의 대화 로직(`engine/web/session.js`).
- Swift: `cd engine/apple/AvatarEngine && xcodebuild test -scheme AvatarEngine -destination 'platform=iOS Simulator,name=iPhone 15 Pro,OS=17.5'`. `testAnAvatarIsDrawnOnAMetalLayer`가 시뮬레이터의 Metal로 GPU surface를 확인한다(`build-ios.sh`로 만든 GPU 포함 엔진).
- GPU: `cd engine && cargo test --release --features gpu -p avatar-engine --test gpu_render -- --nocapture`(기준 그림·CPU 그림과 비교, 그림은 `engine/fixtures/out/gpu/`), `cargo test --release -p avatar-ffi --features gpu --test gpu`(맥의 `CAMetalLayer`에 그리기, 오류). Metal·Vulkan이 없는 기계에서는 건너뛴다고 출력한다. 그리기(`draw.rs`, `gpu.rs`)를 고치면 둘 다 돌린다.

## 예제
세 앱 모두 두 아바타(왼쪽 상대, 오른쪽 나)가 있고, 글을 쓰고 「상대로 보내기」「나로 보내기」를 누르면 두 아바타가 연기한다. 계획은 기기에서 만든다.
- 말풍선: 지금 말하는 대사(엔진의 `lines()`가 준 글이라 대괄호 태그가 빠져 있다. 「한꺼번에 표시」가 꺼져 있으면 말한 글자 수까지), 지난 메시지 몇 개(사용자가 친 그대로), 입력창, 오류(엔진의 오류 메시지만 보이고 쓴 글은 보이지 않는다), 샘플 선택과 「다시」 버튼, 「한꺼번에 표시」, 상태줄(계획 N ms · 그리기 N ms, 두 명).
- 샘플을 고르면 새 대화가 열려 그 대화의 글을 도착 시각 없이 계획하고 처음부터 재생한다(스튜디오 채팅 탭의 같은 대화와 나란히 볼 수 있다). 「다시」는 고른 샘플을 새 대화로 처음부터 다시 재생한다. 고른 샘플이 없으면 웹과 iOS에서는 버튼이 꺼져 있고, Android에서는 켜져 있되 아무 일도 하지 않는다. 샘플 목록의 빈 칸(「샘플 고르기」, Android는 「샘플」)을 고르면 웹과 iOS는 빈 대화를 열고, Android는 아무것도 바꾸지 않아서 그 뒤 「다시」는 앞서 고른 샘플을 다시 재생한다. 샘플 글은 `chat_samples.json`에서 온다. 「한꺼번에 표시」를 바꾸면 새 빈 대화가 열린다. Android 예제는 빈 대화에서 시작하고(샘플 목록의 첫 칸은 빈 「샘플」), 키보드는 보내기를 누르면 닫히며, 세로 화면으로 고정이다.
- 메시지를 보낼 때마다 계획하고 0.2초 섞어 갈아타며, 30초마다 다시 계획한다(눈에 보이는 변화는 없다). 이 계획 시간에는 `say`가 들어 있다.
- 오류 종류에 따라 입력창이 다르다. `Refused`면 글을 입력창에 남기고 오류 메시지를 보여 준다. 메시지는 대화에 들어갔는데 그 뒤 계획 만들기나 갈아타기가 실패하면 메시지는 목록에 보이고 입력창은 비우며 오류를 보여 준다. 그 메시지는 다음에 성공하는 계획부터 연기된다(예제는 30초마다 다시 계획한다).
- 예제의 시계는 프레임마다 흐른 시간을 더한 값이고 한 프레임의 증가분은 0.1초로 자른다. 앱이 백그라운드에 있던 시간은 시계에 들어가지 않는다.
- 효과 샘플(하트 눈·눈물·침)은 `catalog/chat_samples.json`에 효과를 켜는 대화가 없어서 `pipeline/engine_bundle.py`가 시험용으로만 따로 만든다.

| | 만들고 실행 | 직접 입력 없이 확인하는 스위치(autodemo) |
|---|---|---|
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh`가 `bundle`과 `chat_samples.json`을 링크로 내준다(커밋하지 않는다) | 주소에 `?autodemo=1`: 첫 샘플의 글을 첫 메시지는 0초에, 이어서 2초 간격으로 보내고 마지막 메시지 35초 뒤 `autodemo done`. 콘솔 접두사 `[avatar]` |
| iOS | 순서대로: `engine/scripts/fixtures.sh`, `engine/scripts/build-llama-apple.sh`(없으면 `ActingModel` 패키지를 풀 수 없어 빌드가 실패한다), `engine/scripts/build-ios.sh`, 모델을 앱에 넣으려면 옆 저장소 tokki-models에서 `git lfs pull`(모델 파일 두 개, 「만들기와 모델 파일」), `cd engine/apple/Example && xcodegen generate`, Xcode에서 서명 팀을 골라 실행. `project.yml`이 `chat_samples.json`을 앱 자원으로 넣는다 | 실행 인자 `-autodemo` (예: `xcrun simctl launch --console-pty booted dev.avatar.AvatarExample -autodemo`). Xcode 콘솔에 `plan … ms`, `frame ms … (two avatars)` |
| Android | `engine/scripts/build-android.sh`가 묶음과 `chat_samples.json`을 앱 assets로 복사한다. `cd engine/android && ./gradlew assembleDebug` | 인텐트 `--ez autodemo true` (예: `adb shell am start -n dev.avatar.example/.MainActivity --ez autodemo true`). `adb logcat -s avatar` |

- 메시지마다 `plan … ms`, 1초마다 프레임 시간, 30초 재계획 줄이 로그에 찍힌다.
- 웹 예제의 대화 로직(시계, 재계획, 핸들 해제)은 화면과 분리한 `engine/web/session.js`에 있고 `example_smoke.mjs`가 같은 코드를 가짜 시계로 돌린다.
- 예제의 두 아바타 조합은 앱 코드의 상수다. 예전에는 샘플 계획 목록(`performances/index.json`)에서 읽었다.

### iOS 예제의 모델 판정
- 시작할 때 모델 파일이 앱 안에 있으면 백그라운드에서 읽는다(상태줄 「모델 읽는 중」). 읽는 동안과 모델이 없을 때는 단어 규칙으로 연기한다. 모델이 준비되면 「모델로 판정」 스위치를 켤 수 있다. 스위치 아래에는 「끄면 유해 표현을 거르지 않음」이라고 적혀 있다.
- 메시지는 보내자마자 판정 줄에 서고(목록에 흐리게 보인다), 판정이 끝나면 연기한다. 걸러진 메시지는 「가려진 메시지」로 보이고, 답을 살펴볼 수 없었던 메시지(`judgeRead`가 던짐, 답이 끝나지 않음, 요청이 너무 길거나 NUL 문자가 있음)는 오류 표시와 함께 연기하지 않는다. 앞 대화는 메시지를 보낸 쪽 기준으로 만든다(상대로 보낸 메시지에서는 내 메시지가 「상대 쪽」이다). 스위치를 끄고 보낸 메시지는 같은 줄을 지나지만 모델 없이 규칙으로 간다. 스위치를 끈 뒤에도 켜고 보낸 메시지는 모델이 판정한다. 판정 요청이 거절되면(글이 길다 등) 입력창에 글을 남기고 엔진의 메시지를 보여 준다.
- 상태줄은 `모델 · 판정 N ms · 계획 N ms · 그리기 N ms (두 명)` 또는 `규칙 · …`이다. 판정 시간 옆의 계획 시간에는 `say`가 들어 있다. 메시지마다 로그 한 줄이 찍힌다: `judge N ms (tokens N, model|rule) plan N ms (message N, at N s)`. 가려진 메시지는 `judge N ms (tokens N, blocked <분류>) not said`로 계획 부분 없이 찍히고, 기기에서 모델의 생성이 요청이 너무 길거나 잘못된 것이 아닌 다른 이유로 실패해 규칙으로 간 메시지는 `rule (model failed)`, 연기하지 않은 메시지는 `judge N ms (error unfinished|too long|invalid|Refused|Engine)`로 찍힌다. `labels: …` 줄은 연기한 메시지(단어 규칙으로 연기했으면 `rule`)와 가려진 메시지(`blocked <분류>`)의 판정 줄 바로 아래에 찍히고, 연기하지 않은 메시지(오류 줄)에는 없다. 같은 내용이 말풍선 아래에도 작게 보인다. 문장마다 `표정[/의도]/세기`, 확신이 있으면 소수 둘째 자리까지, `hold`, 숨긴 감정 `hidden <감정>@<문장 번호>`, 가려졌으면 `blocked <분류>`, 규칙이면 `rule`이다(예: `joy/0.7 1.00, joy/ask/0.4 0.93`). 글과 모델의 답 글은 싣지 않고 라벨 이름만 싣는다. 폰의 판정을 스튜디오와 견주는 방법이 이 줄이다. 같은 글을 같은 앞 대화로 스튜디오 채팅 탭에 넣고 라벨을 비교한다. 세기는 모델의 1~3 단계가 엔진을 거쳐 바뀐 값이다.
- 샘플을 고르면 「모델로 판정」이 꺼져 있을 때는 지금처럼 한꺼번에 계획하고, 켜져 있으면 빈 대화를 열고 샘플의 메시지를 2초 간격으로 보내 모델로 판정한다.
- 실행 인자: `-autodemo`는 첫 샘플의 메시지를 모델로 판정해 2초 간격으로 보내고, 이어서 모델이 가리는 것이 확실한 샘플 하나를 보내 가려지고 연기되지 않는지 로그(`autodemo: the harmful sample was blocked and not said`)로 보여 준 뒤 35초 기다려 `autodemo done`을 찍는다. `-autodemo-rules`는 스위치를 끈 같은 시연(유해 표현 샘플 없음)이다. 두 시연은 시작할 때 앞 대화를 만드는 함수를 자체 점검해 `context ok`를 찍는다. 시험용 인자 `-inject-unfinished`와 `-inject-too-long`은 시연에서 두 번째로 모델에게 묻는 메시지가 끝나지 않은 답, 너무 긴 요청으로 실패한 것처럼 만든다(시뮬레이터에서는 실제 메시지로 이 길에 닿을 수 없다). 시뮬레이터 실행 예: `xcrun simctl launch --console-pty booted dev.avatar.AvatarExample -autodemo`.
- 모델을 읽다 실패했을 때(예: 실행 직후 앱을 떠남) 앱으로 돌아오면 한 번 다시 읽는다. 이 재시도는 실패를 만들 방법이 없어서 돌려 보지 못했다.

### 사용자가 아이폰에서 해 볼 것
폰에서 잰 것은 하나도 없다. 다음은 소유자가 아이폰에서 해 볼 일이다.
1. 빌드 전에 옆 저장소 tokki-models에서 `git lfs pull`을 한다(모델 파일이 거기 `output/`에 Git LFS로 있어서, 하지 않으면 스크립트가 포인터 파일이라며 앱에 넣지 않는다. 「만들기와 모델 파일」). `engine/scripts/build-llama-apple.sh`, `engine/scripts/build-ios.sh`, `xcodegen generate`를 돌린 뒤 Xcode에서 타깃의 서명 팀을 고른다. 앱이 아이폰에서 뜨고 모델을 찾는지 본다: 콘솔에 `model loaded in N s (gpu)`, 상태줄에 `모델 · 판정 …`. 앱 안의 모델 복사는 코드 서명이 걸리므로 시뮬레이터용으로만 돌려 보았고 기기 빌드에서는 확인하지 못했다. 모델이 없다고 나오면 빌드 로그에서 `acting model bundled`를 찾는다. 두 번째 빌드가 빠른지도 본다(`acting model already bundled`가 찍히고 Xcode가 1.3 GB를 다시 보내지 않는다).
2. 앱을 켜면 상태줄이 「모델 읽는 중」에서 `모델 · 판정 N ms · …`로 바뀐다. 읽는 시간은 두 번째 실행부터 0.3~2초 정도로 예상한다. 실행 직후 읽기가 실패했으면 앱을 한 번 떠났다 돌아오면 다시 읽는다.
3. 메시지를 보낸다. 콘솔에 메시지마다 `judge N ms`가 찍히고, GPU에서는 0.15~0.3초 정도로 예상한다. 메시지는 연기될 때까지 목록에 흐리게 보인다. 말풍선 아래에 판정의 `labels:` 줄이 작게 보인다. 같은 글과 같은 앞 대화를 스튜디오 채팅 탭에 넣었을 때의 라벨과 견준다.
4. 「상대로 보내기」로 메시지를 보낸 뒤 이어서 보낸다. 모델에게 가는 앞 대화는 보낸 쪽 기준이다. 스튜디오에서 같은 보낸 쪽으로 넣었을 때의 `labels:`와 견준다.
5. 단어 규칙과 달리 연기될 만한 메시지를 「모델로 판정」을 끄고 켜서 비교한다: 슬픈 말 뒤의 「아 진짜 괜찮아ㅋㅋ」(걱정 위에 웃음), 「고마워... 근데 좀 서운했어」(고마움 뒤에 서운함), 「와 대박 합격했어!!!」(기쁨, 세기는 느낌표와 판정의 단계).
6. 자동 시연이 보내는 유해 표현 샘플(소스의 `autodemoHarmfulText`, 기록한 답 60개 가운데 하나)을 직접 보내 목록에 「가려진 메시지」로 보이고 아바타가 연기하지 않는지 본다. 스위치를 끄면(「끄면 유해 표현을 거르지 않음」) 같은 글을 규칙이 연기한다. 이모지 2,000개쯤의 아주 긴 메시지는 오류 표시가 붙고 연기되지 않으며 콘솔에 `error too long`이 찍혀야 한다.
7. 스위치를 껐다 켠다(읽는 중이거나 모델이 없으면 스위치를 누를 수 없다). 켜고 보낸 메시지는 대기 중에 스위치를 꺼도 모델이 판정한다.
8. 스위치를 켜고 샘플을 고르면 메시지가 2초 간격으로 판정되어 온다. 판정 중에 다른 샘플을 고르면 앞의 것이 멈춘다.
9. 메시지를 보내고 판정 중에 홈 화면으로 나갔다 돌아온다. 돌아온 뒤 그 메시지가 연기되는지(콘솔 `judge paused (background)`, `judge resumed`), 충돌이나 Metal 오류가 없는지 본다. 이 GPU 동작은 기기에서 확인하지 못했다.
10. 한글 입력: 「안녕」을 치고 보내기를 바로 눌러 메시지가 「안녕」인지 본다. 2,000자를 넘는 글은 입력창에 남고 엔진의 메시지가 보여야 한다.
11. 메모리: 모델을 읽은 뒤 기기에서의 메모리 사용량(Xcode의 메모리 그래프)을 본다. 맥에서는 읽은 뒤 약 330 MB(GPU)였다.
12. 같은 글 서너 개를 스튜디오 채팅 탭(모델을 켠 상태)에 넣었을 때와 아이폰에서 보낼 때 연기가 같은지 눈으로 보고 `labels:` 줄로도 견준다. 문장 수, 표정, 의도, 세기, 확신이 같아야 한다. 확신이 0.5 근처인 문장은 아이폰 GPU에 따라 다른 쪽으로 갈 수 있다.

## 잰 숫자
측정은 모두 이 개발 맥(애플 실리콘)에서 했다. 맥 release 빌드, iOS 시뮬레이터, Android 에뮬레이터이고 **계획 만들기와 대화에 대한 측정 가운데 실기기(폰)에서 잰 것은 하나도 없다.** 실기기 숫자는 연기 계획 만들기를 넣기 전에 아이폰 14 Pro에서 한 아바타로 잰 프레임 시간 하나뿐이다(약 2.2 ms). 시뮬레이터와 에뮬레이터는 맥의 CPU로 돌아서 폰과 다르다. 실기기, Android 기기, 브라우저는 예제 앱에서 직접 잰다.

### 대화를 계획하는 시간
| 무엇 | 환경 | 값 | 근거 |
|---|---|---|---|
| 대화 하나를 한 번에 계획(`perform_chat`, 두 아바타): 인사 대화(줄 4, 13.0초) | 맥 release | 0.65 ms | `planner_plans` 시간 재기 |
| 대화 하나를 한 번에 계획(`perform_chat`, 두 아바타): 가장 긴 기준 대화(줄 3, 124.2초, 긴 메시지) | 맥 release | 4.41 ms | `planner_plans` 시간 재기 |
| 대화 하나를 한 번에 계획(`perform_chat`, 두 아바타): 같은 인사 대화를 15번 이어 붙인 60줄(168.2초) | 맥 release | 8.68 ms | `planner_plans` 시간 재기 |
| 메시지 하나(`say` + `plans`): 대화 5줄 | 맥 release | 1.88 ms | `chat` 시간 재기(최종 실행) |
| 메시지 하나(`say` + `plans`): 대화 20줄 | 맥 release | 7.96 ms | `chat` 시간 재기(최종 실행) |
| 메시지 하나(`say` + `plans`): 대화 60줄(계획 361초) | 맥 release | 25.69 ms | `chat` 시간 재기(최종 실행) |
| 메시지 하나: 쉬지 않고 오가는 600줄, 76분(접히지 않은 줄이 최대 160줄) | 맥 release | 가장 긴 것이 68.99 ms | `chat` 시간 재기(최종 실행) |
| 메시지 하나: 쉬지 않는 대화가 강제 접기 직전일 때 최악 | 맥 release | 98 ms(기본 말 빠르기), 170 ms(초당 40음절) | 최종 점검에서 잼 |
| `say` 하나: 악의적인 2,000자 글 | 맥 release | 107 ms(`"좋아. 슬퍼. "` 반복, 말하는 대로), 56 ms(`"a."` × 1,000, 한꺼번에). 그 글이 아직 접히지 않은 줄 안에 있는 동안 `plans`도 그만큼 든다 | 최종 점검에서 잼 |
| 메시지 하나(`say` + `plans`): 샘플 `heaven` 11개 메시지 × 3회 | iOS 시뮬레이터(release Rust, debug Swift, iPhone 15 Pro, iOS 17.5) | 평균 2.74 ms, 최대 6.07 ms | Swift 시험 |
| 예제 앱의 메시지당 `say` + `plans`(autodemo, 줄 4개의 마지막 실행) | iOS 시뮬레이터 | 0.6~1.4 ms, 30초 재계획(`plans`만) 0.8 ms | 콘솔 로그 |
| 예제 앱의 메시지당 `say` + `plans`(autodemo, 줄 4개의 마지막 실행) | Android 에뮬레이터(Pixel 8 API 34, arm64, 이 맥) | 2.4~8.6 ms, 30초 재계획 1.2~2.0 ms | `adb logcat` |

한 메시지는 대화 전체를 두 번 계획한다(`say`가 검증용으로, `plans`가 쓸 계획으로). 비용은 아직 접히지 않은 줄(마지막으로 접은 뒤의 줄) 수에 거의 비례한다.

### 프레임 시간
| 환경 | 무엇 | 값 |
|---|---|---|
| 맥 release | 연기 프레임당(`seek` + `render` 545×763, 인사 대화 나의 계획, 기본 조합, 600장 평균) | 약 0.65 ms |
| 맥 release | 연기 이전, 연기 없이 그리기만 | 약 1.0 ms |
| iOS 시뮬레이터 | 예제 앱 두 아바타 프레임(`frame ms … (two avatars)`, autodemo 한 번의 59줄, 1.8~2.1 ms) | 평균 약 1.9 ms |
| iOS 시뮬레이터 | 연기 프레임당 아바타 하나(`seek` + 그리기, Swift 시험) | 2.1 ms |
| iOS 시뮬레이터 | `renderInto` / 복사해서 받는 `render`(60장 평균) | 약 0.7 ms / 약 3.7 ms |
| Android 에뮬레이터 | 예제 앱 두 아바타 프레임(Bitmap 복사 두 번 포함, 로그 1초 평균, autodemo 한 번의 마지막 실행) | 2.8~3.6 ms |
| 웹 Node | 두 아바타의 `seek` + 그리기(545×763, 캔버스 올리기 제외, 2,208프레임, `example_smoke.mjs`가 찍는 값) | 평균 3.3 ms |
| 아이폰 14 Pro(실기기, 연기 이전 예제) | 한 아바타 계산·그리기 `renderInto` | 약 2.2 ms (60 fps 한 프레임 16.7 ms의 약 13%). 연기 계획 만들기를 넣기 전, 한 아바타 예제로 직접 잰 값이며 대화 예제로는 재지 않았다 |
| 맥 release | 헤어(hair001, 60초 대기 계획): 끝까지 한 번에 `seek` / 프레임마다 `seek` 1,801번(`hair.rs`의 `measure_the_hair_of_a_long_plan`, `--ignored`) | 25 ms / 63 ms(프레임당 0.035 ms) |

### 크기와 준비 시간
| 무엇 | 전 | 후 |
|---|---|---|
| `shared.json` | 연기 규칙 데이터(`rules`) 이전 968,664바이트(gzip 135,096) | 1,007,019바이트(gzip 146,505), `rules`로 38,355바이트 늘었다. 지금 파일은 1,007,994바이트 |
| wasm(`engine/web/pkg/avatar_web_bg.wasm`, release, wasm-opt) | 1,238,965바이트(gzip 447 KB, 연기 재생을 넣은 직후에 적어 둔 값) | 1,784,876바이트(gzip 654,220바이트), 약 44% 커졌다. 중간 기록: 연기 규칙 데이터 후 1,426,798바이트, 대화 API 직전 1,446,527바이트(gzip 515,361바이트) |
| 기준 파일(`fixtures.sh`) | 약 10.7초 | 약 28초. `planner/` 약 79 MB. 이 파일들은 커밋하지 않는다 |

### 모델로 판정하는 시간과 크기
폰에서 잰 값은 없다. 맥(M3 Max)과 iOS 시뮬레이터(맥의 CPU)에서 잰 값이다(M3 Pro라고 적은 줄만 그 맥). 모델 파일은 파일 캐시에 올라 있었다.
| 무엇 | 환경 | 값 | 근거 |
|---|---|---|---|
| 메시지 하나의 판정(생성) | 맥 GPU, release | 평균 0.169초, 최대 0.270초 (60개) | `swift test`가 찍는 값 |
| 〃 | 맥 GPU, debug | 평균 0.193초, 최대 0.323초 (60개) | 〃 |
| 〃 | 스튜디오의 llama-server(참고) | 평균 0.148초, 최대 0.253초 (60개, 서버의 프롬프트 캐시 사용) | `tools/record_judge.py` 기록 |
| 〃 | 맥 CPU(GPU 없이, macOS 조각은 arm64 + x86_64 그대로) | 평균 5.47초, 최대 7.86초 (21개). M3 Pro에서는 평균 7.81초, 최대 11.15초 | `swift test` |
| 〃 | iPhone 18 Pro 시뮬레이터(iOS 27.0, CPU, M3 Pro, 시뮬레이터 조각 arm64만) | 평균 0.453초, 최대 0.759초 (21개) | `xcodebuild test` |
| 〃 | 시뮬레이터 조각이 arm64 + x86_64였을 때: iPhone 16 시뮬레이터(iOS 18.0, CPU) | 평균 5.48초, 최대 7.87초 (21개) | `xcodebuild test` |
| 예제 앱의 판정(토큰 8~11개) | 시뮬레이터 조각이 arm64 + x86_64였을 때: iPhone 15 Pro 시뮬레이터(iOS 17.5, CPU) | 4.0~7.2초(실행 두 번의 범위). 이어지는 `say` + `plans`는 0.7~1.3 ms. arm64만으로 만든 뒤에는 예제 앱으로 재지 않았다 | `-autodemo` 로그 |
| 모델 읽기 | 맥 GPU / 맥 CPU / 시뮬레이터 | 0.26~0.35초 / 1.26초 / 1.3~1.8초 (앱을 설치한 직후 첫 실행은 21초) | `swift test`, `-autodemo` 로그 |
| 읽은 뒤 메모리(`phys_footprint`, 컨텍스트 4096토큰) | 맥 GPU / 맥 CPU | 328 MB / 1,405 MB | `swift test`(시험을 하나씩 돌려 잼) |
| llama.cpp 프레임워크(`llama.xcframework`) 바이너리 | iOS 기기용 / 시뮬레이터용 / macOS용 | 8.1 MB / 17 MB / 17 MB (폴더 전체는 디버그 심볼 포함 434 MB) | 빌드 결과 |
| 모델 파일 | | 1,274,396,096바이트(1.3 GB), 앱에 넣으면 앱이 그만큼 커진다. 모델을 넣은 앱의 크기는 재지 않았다 | 기록 파일 |
| 프레임워크를 빌드하는 시간 | 맥 | 세 조각에 약 2분 40초 | `build-llama-apple.sh` |
| 판정의 기준 파일 | | `engine/fixtures/out/judge/` 약 2.5 MB, 기록 `engine/fixtures/judge_recorded.json` 112 KB | `fixtures.sh` 결과 |

맥 CPU가 느린 것은(시뮬레이터도 그랬다) llama.cpp의 `build-xcframework.sh`가 그 조각을 arm64와 x86_64를 한 번에 빌드하기 때문이다. 그러면 llama.cpp의 CPU 코드가 어느 프로세서용인지 알아보지 못해 NEON 없는 일반 계산으로 만들어진다(cmake가 `Unknown CPU architecture. Falling back to generic implementations`라고 알린다). 같은 소스를 CPU 전용으로 빌드해 `llama-bench`로 재면(M3 Pro, 스레드 8, 프롬프트 512 / 생성 16토큰) 둘을 한 번에 빌드한 것은 초당 13.9 / 9.1토큰, arm64만 빌드한 것은 297 / 61토큰이다. 스레드 수는 원인이 아니다(M3 Pro의 맥 CPU에서 8개 7.81초, 6개 7.99초, 4개 10.98초). 그래서 `build-llama-apple.sh`는 시뮬레이터 조각을 arm64만으로 만든다. 기기 조각은 원래 arm64만이고, macOS 조각은 GPU로 계산하므로 그대로 두었다(GPU 없이 돌리는 맥의 시험만 느리다). 기기는 GPU를 쓰지만 폰에서 재 보지 않았다. 판정 시간이 시작 여유 1초를 넘으면 그만큼 말이 늦어진다.

이전 실험(폰에서 따로 한 측정): iPhone 14 Pro의 GPU에서 다른 llama.cpp 버전(`36a7391`)으로 같은 모델을 돌렸을 때 메시지당 약 0.8초였고, 그 21개 메시지의 답 글이 맥과 같았다. 확률은 비교하지 않았다.

iOS 예제의 「측정」으로 잰 값(iPhone 14 Pro, GPU, 기록한 메시지 60개를 쉬지 않고):

| 모델 | 조건 | 평균 / 중간값 / p90 / 최대 | 서버와 같은 답 / 판정 | 앱 메모리 최대 | 발열 |
|---|---|---|---|---|---|
| v5 (Qwen, 2026-10-15, 3회) | iOS 26.7.1, 충전기 뺌 | 0.84~1.00초 / 0.82~0.90 / 1.09~1.40 / 1.35~2.76 | 60/60 / — | 237~240 MB | nominal → fair (한 번 serious) |
| 3차 (Gemma 베이스 + 연기 어댑터, 2026-10-20) | iOS 27.0.1, 식힌 뒤, 충전기 뺌 | 1.23초 / 1.18 / 1.87 / 2.31 | 60/60 / 60/60 (확신 차이 최대 0.001) | 256 MB | nominal → serious |
| 같은 모델 | 발열 fair에서 시작, 충전 중 | 1.81초 / 1.70 / 2.99 / 3.48 | 60/60 / 60/60 | 256 MB | fair → serious |

| 3차, 어댑터를 합친 파일 하나(`gemma4-e2b-acting-c3-Q6_K-p4-v66k.gguf`, 측정용 임시 빌드) | iOS 27.0.1, 식힌 뒤, 충전기 뺌 | 1.16초 / 1.09 / 1.76 / 2.50 | 56/60 / 55/60 (기록이 베이스 + 어댑터의 답이라서. 확신 차이 최대 0.15) | 205 MB | nominal → fair |
| 3차, 지시문 계산을 다음 요청에 이어 씀, Debug | iOS 27.0.1, 충전 중 | 1.01초 / 0.95 / 1.52 / 3.09 (프롬프트 0.37초) | 60/60 / 60/60 | 270 MB | nominal → serious |
| 3차, 지시문 계산을 이어 씀, **Release** | iOS 27.0.1, 식힌 뒤, 충전기 뺌 | **0.86초** / 0.83 / 1.12 / 1.56 (프롬프트 0.31초) | 60/60 / 60/60 | 256 MB | nominal → fair |
| 3차, 앞 대화 미리 읽기 + 추측 생성, **Release** (2026-10-21) | iOS 27.0.1, 충전기 뺌 | **0.66초** / 0.66 / 0.91 / 1.22 (프롬프트 0.17초, 생성 0.49초) | 60/60 / 60/60 (확신 차이 최대 0.001) | 257 MB | nominal → nominal |

- 마지막 줄: 앞 대화가 있는 46개는 미리 읽은 뒤 프롬프트 0.16초(미리 읽기는 메시지 전에 0.27초), 없는 14개는 0.19초. 추측 생성이 단계를 11.1 → 7.6개로 줄였지만 폰에서 한 단계가 무거워져(약 65 ms) 생성은 11% 줄었다. 이 측정은 혼자 다시 묻기도 쟀다(6개, 한 번에 0.59초). 그것까지 넣으면 평균 0.72초, p90 1.22초였고, 그 뒤 다시 묻기를 기본 흐름에서 뺐다. 바로 위 줄과 날짜가 다른 측정이라 같은 실행 안의 비교(`-measure-compare`)는 아직 없다.

- 위 표의 3차는 모두 단어 66,429개 베이스(`v66k`)로 쟀다. 지금 베이스(`v82k`, 단어 81,861개)로는 아이폰에서 아직 재지 않았다. 맥의 llama-server에서는 판정 시간이 같은 수준이었다(같은 날 차례로 잰 판정 평가에서 평균 0.263초 → 0.238초).
- 위의 앞 세 줄과 v5는 Debug 빌드(Xcode의 실행 기본값)다. 앱이 내는 Release 빌드에서 3차는 메시지당 0.86초로 v5의 Debug 측정과 비슷하고, 발열도 fair에서 멈췄다. Release는 같은 조건의 Debug보다 약 15% 빠르다(실행기의 Swift 코드가 최적화된다). 기기에서 잴 때는 Release로 잰다(Xcode: Product → Scheme → Edit Scheme… → Run → Build Configuration).
- 실행기는 요청의 지시문 부분(시스템 턴)을 계산해 두고, 다음 요청이 같은 지시문·같은 어댑터 세기면 이어 쓴다. 프롬프트는 늘 같은 경계로 나눠 넣고 지시문이 첫 조각이라 결과는 비트까지 같다(시험: 다른 요청 뒤에 다시 물은 답이 처음과 같다). 맥에서는 시간 차이가 잡음 수준이었다.
- Debug에서 3차는 토큰 하나에 약 110 ms(v5 약 80 ms)로 1.4배 느리다. 끝 무렵 발열이 serious가 되면 2초 안팎으로 늘었다.
- 어댑터를 따로 얹는 비용은 평균 약 0.07초(6%, 토큰당 110 ms 대 104 ms)다. 합친 파일을 쓰면 번역용 베이스를 따로 가져야 해서(약 4 GB) 앱은 베이스 + 어댑터를 쓴다. 3차가 v5보다 느린 것은 대부분 Gemma 모델 자체의 계산이다.
- 앱 메모리 최대는 앱 프로세스의 값이고, 읽어 들인 모델 파일이 차지하는 메모리는 다 잡히지 않을 수 있다.

### 연기 재생까지 (연기 계획 만들기 이전에 잰 값)
| 항목 | 값 |
|---|---|
| 묶음 크기(시험 조합 다섯의 아이템과 공통 파일, JSON) | 2.3 MB (아이템 1.2 MB, `shared.json` 969 KB, `catalog.json` 170 KB). 지금 `shared.json`은 1.0 MB |
| 카탈로그 전체 묶음 | 아이템 376개(다른 아이템의 그림을 쓰는 것 20개 더), 16.4 MB, gzip 3.5 MB. 내보내기 90초. 아이템 하나 평균 40 KB, 가장 큰 것은 `bottom012` 879 KB |
| `shared.json` | 반응표가 있던 형식 1: 346 KB(gzip 39 KB) → 반응표를 뺀 뒤 14 KB(gzip 3 KB) → 연기 클립을 더한 뒤 969 KB(gzip 139 KB). 몸짓 클립은 모션 타입 여섯에서 내용이 같으면 한 번만 담는다(몸짓 28종) |
| 아바타 하나에 필요한 것(연기 이전) | 공통 파일 셋(`catalog`·`shared`·`manifest`) 561 KB(gzip 68 KB) + 기본 조합의 아이템 410 KB(gzip 65 KB) |
| 연기 계획(파이썬이 만든 JSON) | 인사 대화(13초) 아바타 한 명분 약 16.5 KB. 샘플 여섯의 계획 열두 개를 모두 합쳐 187 KB |
| 전체 묶음 읽기(맥 release) | 파일 읽기 30 ms, 해석 51 ms. 조립은 아바타 하나 약 0.6 ms |
| 모든 아이템 그리기 | 396개(그림을 나눠 쓰는 것 포함)를 기본 아바타에 입혀 팔·다리를 끝까지 움직여도 빠진 것·멈춤 없음. 한 장 평균 1.1 ms(맥 release) |
| 기준 그림과의 차이(가장 큰 것) | 0.126% 픽셀 (gloves, fold_left). 기준은 0.3% |
| Android `libavatar_ffi.so` | arm64 1.7 MB (APK 안 압축 1.16 MB), armv7 1.4 MB, x86_64 2.0 MB. 디버그 APK 5.9 MB. 연기 계획 만들기를 더하기 전 값이다 |
| Android 에뮬레이터 프레임당(연기 이전) | 약 1.0 ms (계산 + `renderInto` + Bitmap 복사) |

## 아직 안 하는 것
- Android와 웹에서 모델 실행(iOS만 한다. Android는 만들지 않았고 할지도 정하지 않았다. 브라우저에서 1.3 GB 모델은 별개의 문제다). 글자가 들어오는 대로 연기하기(스트리밍), 목소리에 입 맞추기.
- 밀린 메시지 저절로 건너뛰기. 같은 쪽 메시지가 차례를 기다리면 합쳐서 연기하지만, 양쪽 메시지가 번갈아 쌓이면 여전히 차례로 연기하고 300초 넘게 밀리면 `say`가 거절한다(앱이 `interrupt`로 연기를 중단할 수는 있다).
- Android의 GPU 그리기. 다음 단계로 정했다: Vulkan 1.1 이상 기기만 GPU, 나머지는 CPU. 코어(`gpu.rs`)는 Vulkan으로도 빌드되지만 `GpuSurface`가 Android의 화면(`ANativeWindow`)을 받는 길과 실기기 시험이 없다. 웹은 CPU 그대로다.
- 내려받기·캐시, 배포.

## 설계와 다른 API
팔은 팔꿈치만 받는다: `setArm(side, fore)`. 어깨는 고정이라 위팔 각도는 받지 않는다.

웹(wasm)은 모바일과 모양이 다르다.
- 묶음 클래스 이름이 `Bundle`이다(모바일은 `AvatarBundle`).
- 조합(selection)을 맵이 아니라 JSON 문자열로 받는다.
- 팔은 `setArm(left: boolean, fore)`로 쪽을 불리언으로 고른다(모바일은 `setArm(side, fore)`).
- `missing()`은 속성이 아니라 메서드다(모바일·웹 모두 `missing()` 호출).
- `Chat`은 `Chat.with(bundle, rate, atOnce, seed)`로 인자를 준다(`new Chat(bundle)`은 기본값). `say`는 `Who` 대신 `mine`(불리언)을 받고 번호를 숫자로 돌려준다. `lines()`는 `linesJson()`, `said`는 `saidLine`·`saidChars`로 나뉘고, `ChatPlans`는 `takeMe()`·`takeOther()`로 계획을 한 번씩 꺼낸다.
- `playBlended`는 모바일·웹 모두 `play`와 이름이 다르다.
- 오류는 던져진 `Error`의 `name`(`"Refused"` / `"EngineError"`)으로 구분한다. 모바일은 오류 타입의 경우(`Refused` / `Engine`)로 구분한다.

묶음에 파일이 없는 아이템은 묶음을 실패시키지 않는다. 엔진이 나머지를 그리고 그 아이템을 `missing()`에 올린다. 앱이 아이템을 하나씩 내려받는 쓰임을 위한 것이다. 형식이 깨진 묶음(JSON 오류, 표 길이 불일치, 관절·`slots` 누락, 뼈 부모 순환)은 패닉이 아니라 `EngineError::Format`으로 돌려준다.

조합(selection)의 값이 빈 문자열이면 그 슬롯은 비운 것이다. 키가 없을 때와 달리 카탈로그의 기본 아이템도 쓰지 않는다(앱의 조합이 `null` 로 「비움」을 나타낼 때 빈 문자열로 넘긴다). 조합에 든 id 를 묶음의 카탈로그가 모르면(없는 아이템, 없는 슬롯, 없는 팔레트 색) 그 아이템 없이 그리고 `missing()` 에 `슬롯/id` 로 올린다. 앱의 카탈로그가 묶음보다 새로울 때 앱이 알아챌 수 있게 하려는 것이다.

## GPU 그리기
CPU 그리기(`renderInto`)를 그대로 두고, Metal이 되는 iOS 기기에서는 GPU로 그린다. 기능(Cargo feature) `gpu`로 들어가며, `build-ios.sh`가 켜서 빌드한다. 웹과 Android 빌드에는 들어가지 않는다(바인딩에는 같은 이름이 있고 「GPU 없음」 오류를 낸다).

나뉜 일:
- `draw::frame`(`core/src/draw.rs`): 그 순간의 모양. 뼈 행렬, 스킨·모양 변형한 점, 색(틴트), 알파, 채우기 규칙, 선 속성을 뒤에서 앞 순서로 낸다. CPU(`draw::raster`, tiny-skia)와 GPU가 같은 것을 읽는다. 이렇게 나눈 뒤에도 CPU 그림은 비트까지 같다(기준 포즈 183장).
- `gpu`(`core/src/gpu.rs`): 모양을 lyon으로 삼각형으로 쪼개 wgpu(Metal·Vulkan만, GL 없음)로 그린다.
  - 4x 멀티샘플로 그린다.
  - 모양마다 스텐실 값을 따로 둔다. 그래서 한 모양은 한 샘플에 한 번만 칠해진다. 반투명 선(옷 윤곽 15% 검정)의 삼각형이 이음매에서 겹쳐 진해지지 않게 하려는 것이다.
  - 한 픽셀보다 가는 선은 한 픽셀 폭으로 그리고 그만큼 옅게 한다(tiny-skia가 가는 선을 그리는 방식).
  - 색은 쓴 값 그대로 섞는다. sRGB 변환 없이 premultiplied로, tiny-skia와 같다.
  - 투명 모드도 같은 뜻이다.
- 바인딩(`ffi/mobile`):
  - `GpuContext()`: 기기 하나에 하나다. 없으면 `MobileError.Gpu`를 던진다.
  - `GpuSurface(context:layer:width:height:)`: 앱의 `CAMetalLayer` 주소를 받는다. 레이어는 surface가 살아 있는 동안 붙잡아 둔다.
  - `resize`.
  - `draw(engine:)`: 엔진의 지금 자세를 그려 보이면 참이다. 레이어가 지금 받지 못하면 거짓이다(다음 프레임에 다시 한다).
  - surface는 엔진이 투명이면 레이어를 투명으로, 아니면 불투명으로 스스로 맞춘다.

**CPU로 넘어가는 경우**: `GpuContext()`가 던짐(Metal 없음, 4x 멀티샘플을 못 함, 열리지 않음), `GpuSurface`가 던짐(레이어를 쓸 수 없음), `draw`·`resize`가 던짐(GPU 오류, 장치 잃음, 레이어 잃음). 모두 `MobileError.Gpu`다. 엔진 안의 GPU 오류와 장치 잃음은 콜백으로 받아 표시해 두고, 그 뒤로는 모든 surface가 던진다. GPU를 거치는 중의 패닉도 잡아서 `Gpu` 오류로 바꾼다. 예제는 한 번 실패하면 그 실행이 끝날 때까지 CPU로 그린다.

**앱이 지킬 것**: 앱이 포그라운드에 없을 때(비활성·백그라운드)는 `draw`를 부르지 않는다. iOS는 백그라운드의 GPU 작업을 거절한다. 판정 모델이 멈추는 자리와 같다. 레이어의 `drawableSize`는 화면 픽셀(포인트 × `contentsScale`)로 두고, 바뀌면 `resize`한다. 그림은 레이어 크기에 맞춰 가운데에 놓인다(CPU와 같은 맞춤).

| 무엇 | 값 | 근거 |
|---|---|---|
| 기준 그림과의 차이(가장 큰 것) | GPU 0.125%, CPU 0.126% (gloves fold_left). 기준은 0.3% | `cargo test --release -p avatar-engine --features gpu --test gpu_render -- --nocapture` (M3 Pro, Metal) |
| CPU 그림과의 차이 | 채널 차이가 40을 넘는 픽셀이 가장 많은 자세에서 0.096%(coat legs). 모두 가장자리이고 확대해도 눈으로 구별되지 않는다. GPU 가장자리가 아주 조금 더 계단진다(4x 샘플, tiny-skia는 16단계) | 같은 시험, 확대 비교 |
| 예제 앱 두 아바타 프레임 | 시뮬레이터(iPhone 17 Pro, Xcode 27) GPU 2~4.5 ms, CPU 3~3.7 ms. GPU는 레이어 크기(화면 픽셀, CPU보다 큼)로 그린다 | `frame ms … (two avatars, gpu|cpu)` |
| 첫 프레임 | 그리기 설정(셰이더)을 `GpuContext()`에서 미리 만든다. 그러지 않으면 첫 프레임이 약 0.2초 멈췄다 | 시뮬레이터 로그 |
| 앱 실행 파일 크기 | GPU를 넣으면 4.37 MB → 9.59 MB(+5.2 MB, wgpu와 셰이더 번역기). Release, arm64 기기용, 서명 없이 | `xcodebuild -configuration Release` |

**CPU로 그리는 경우를 확인한 방법**:
- Metal이 없는 기기에서는 `GpuContext()`가 던진다. 이 경로는 GPU 기능 없이 만든 엔진(`build-ios.sh`에서 `--features gpu`를 뺀 것)으로 그대로 재현된다. 이 엔진으로 예제의 `-autodemo-rules`를 돌리면 처음부터 끝까지 CPU로 그리고(49초, GPU 프레임 0), 스위치가 잠기며, 상태줄에 이유가 나온다. Swift 패키지 시험은 Metal 시험만 건너뛰고 나머지 6개가 통과한다.
- 중간에 실패하는 경우는 `-inject-gpu-failure`로 본다. iOS 27.0과 26.5 시뮬레이터에서 확인했다.
- 실기기는 iPhone 14 Pro(iOS 26.7.1)에서 GPU, 실패 시 CPU, GPU 없는 엔진을 모두 돌렸다(아래 표).
- iOS 16.4는 돌려 보지 못했다. Xcode 27은 iOS 26.0보다 낮은 시뮬레이터를 받을 수 없다(`xcodebuild -downloadPlatform iOS -buildVersion 16.4`, 17.0, 17.5, 18.0, 18.5 모두 「not available for download」). iOS 16·17을 쓰는 기기도 없다. iOS 16 이상이 도는 기기는 모두 Metal이 있으므로 「Metal 없는 기기」는 실제로 없다. 그 경로(`GpuContext()`가 던짐)는 GPU 없는 엔진으로 실기기에서 돌렸다. 대신 기기용 Release 빌드의 최소 버전이 16.4(`vtool`)인지 보고, 앱이 강하게 링크하는 Apple 심볼이 모두 iOS 10 이전부터 있는 것인지 봤다(`CAMetalLayer`, `MTLCreateSystemDefaultDevice`, CoreGraphics 색 공간 상수, `dyld_info -imports`). 그 밖의 새 API는 실행 중에 버전을 확인하고 부른다.

**실기기(iPhone 14 Pro, A16, 120 Hz 화면)**:

| 무엇 | GPU | CPU |
|---|---|---|
| 판정이 없을 때 두 아바타 프레임 | 그리기 스레드에서 5.4 ms, 초당 60프레임을 모두 보임, 메인 스레드 0.0 ms | 메인 스레드에서 2.7 ms, 초당 120프레임 (`-draw-cpu`) |
| GPU를 메인 스레드에서 그렸을 때(고치기 전) | 1초 걸러 한 번씩, 그 1초 동안의 모든 프레임에서 앞 아바타가 drawable을 기다리느라 약 14 ms를 씀(프레임 평균 16.2 ms, 초당 60프레임) | |
| GPU 없는 엔진(Metal 없는 기기와 같은 경로) | | `-autodemo`의 판정 5번과 가림 모두 정상, 끝까지 CPU, 프레임 최대 5.5 ms |
| 실패·전환 | `-inject-gpu-failure`로 CPU로 넘어감, `-flip-drawing` 8번 뒤 GPU로 정상 복귀 | |

그래서 **GPU 프레임은 그리기 스레드에서 그린다.** 레이어의 다음 drawable을 받는 일은 화면을 기다린다. 메인 스레드에서 하면 그동안 UI가 멈춘다. 앞 프레임이 아직 그려지는 중에 온 프레임은 그리지 않고 다음 프레임으로 넘긴다. 앱이 포그라운드를 떠날 때는 그리던 프레임이 끝나기를 기다린다(`renderQueue.sync {}`). 그 뒤로는 GPU 작업이 없다. 120 Hz를 레이어에 허용하는 `CADisableMinimumFrameDurationOnPhone`은 이 기다림을 줄이지 못해 넣지 않았다.

판정 15번의 기록(`Documents/acting-log.jsonl`, 고치기 전): GPU와 CPU 모두 오류 없이 그렸다. 판정 모델(llama.cpp도 Metal)이 도는 동안의 가장 긴 프레임(두 아바타)은 다음과 같다.

| 판정 중 그리기 | 판정 수 | 가장 긴 프레임 (중간값 / 최대) | 16.7 ms를 넘은 판정 | 판정 시간 (4 / 8 / 10 토큰) |
|---|---|---|---|---|
| GPU | 8 | 11.7 / 28.4 ms | 4번 (프레임이 빠짐) | 498~1098 / 750~783 / 845~978 ms |
| CPU | 7 | 4.0 / 5.3 ms | 0 | 472~476 / 714~762 / 807~810 ms |

모델과 그리기가 같은 GPU를 다투면서 프레임이 빠지고 판정도 5~20% 느려졌다. 그래서 **판정 모델이 GPU에서 도는 동안(판정, 「측정」)은 CPU로 그린다.** 예제는 GPU 화면에서 그동안 CPU 그림을 레이어 위에 덮고, 모델이 끝난 뒤 GPU 프레임이 두 번 보이면 걷는다. 레이어는 새 프레임을 보여 주기까지 한 프레임이 걸리기 때문이다. CPU는 GPU 화면일 때 레이어와 같은 크기로 그려서, 바뀌는 순간 선명도가 달라 보이지 않는다. 판정 기록의 `drawing`은 판정 중에 실제로 그린 쪽이고 `screen`은 평소에 그리는 쪽이다. 시뮬레이터는 모델을 CPU로 돌리므로 이 규칙이 켜지지 않는다. `-model-shares-gpu`를 주면 켜서 볼 수 있다.

예제의 실행 인자: `-model-shares-gpu`(시뮬레이터에서도 판정 중 CPU로 그리기를 켠다), `-draw-cpu`(「CPU로 그리기」를 켜고 시작), `-inject-gpu-failure`(3초에 GPU가 실패한 것처럼 처리해 CPU로 넘어가는지 본다), `-flip-drawing`(스위치를 1.5초 간격으로, 일부는 30 ms 간격으로 8번 뒤집는다. Metal 뷰를 거듭 새로 만들어도 surface가 자기 레이어에 붙는지 본다).

## 모바일에서 프레임 받기
매 프레임 그릴 때는 `renderInto(address, length, width, height)`를 쓴다. 앱이 한 번 잡아 둔 메모리에 엔진이 바로 그린다. 복사가 없고 프레임마다 새로 잡는 메모리도 없다.

- `address`는 버퍼의 주소, `length`는 바이트 수로 `width × height × 4`와 같아야 한다. RGBA, 불투명.
- `setTransparent(on: true)`(Kotlin `setTransparent(true)`)를 부르면 배경을 채우지 않는다. 앱이 자기 화면 위에 아바타를 올릴 때 쓴다. 이때 버퍼는 premultiplied RGBA 다(반쯤 덮인 픽셀은 색 × 알파). iOS 는 `CGImageAlphaInfo.premultipliedLast` 로 읽는다. 웹(wasm)에는 내보내지 않았다.
- 주소가 0이거나, 길이가 크기와 맞지 않거나, 크기가 0 또는 한계를 넘으면 `false`를 돌려주고 메모리를 건드리지 않는다.
- **메모리는 앱이 책임진다.** `length` 바이트를 쓸 수 있어야 하고, 호출이 끝날 때까지 살아 있어야 하며, 그동안 다른 곳에서 쓰면 안 된다. 엔진은 이를 확인할 수 없다. 주소가 틀리면 앱의 메모리가 깨진다.
- iOS 예제: `UnsafeMutableRawPointer`로 한 번 잡고, 그 메모리 위의 `CGContext`에서 `makeImage()`로 화면에 올린다.
- Android 예제: `ByteBuffer.allocateDirect`로 한 번 잡고 주소는 JNA의 `Native.getDirectBufferPointer`로 얻는다. 그린 뒤 `Bitmap.copyPixelsFromBuffer`로 한 번 복사한다. Bitmap 메모리에 바로 그리려면 NDK의 JNI 코드가 따로 필요해서 이 복사는 남겼다.

`render(width, height)`는 그대로 있다. 프레임을 `Data` / `ByteArray`로 복사해서 돌려주므로(엔진 버퍼 → `Vec` → UniFFI `RustBuffer` → `Data` / `ByteArray`, 프레임당 약 1.6 MB) 한 장만 뽑을 때 쓴다. 매 프레임 부르면 Android 60 fps에서 초당 약 100 MB가 쓰레기로 쌓인다.

## 알려진 한계
스튜디오(파이썬)와 다르거나 아직 부족한 점이다.

- 연기를 재생할 때는 얼굴 아이템(눈 가림·안경)이 흐려지지 않는다. 스튜디오의 액팅·채팅 탭은 연기의 얼굴 구간에 흐린다. 정해진 모션에서는 엔진도 흐린다.
- 실시간 대화의 대기 동작은 스튜디오에 없는 규칙(메시지 사이를 대기로 보기, 도착할 때 끊기, 접기를 넘어 잇기)으로 놓인다. 같은 대화를 스튜디오 채팅 탭의 「대기 _초 넣기」로 만든 것과 시각이 같지 않다. 대본의 `{"wait"}` 줄 자체는 파이썬과 같다.
- 한쪽 아바타가 지시를 받는 동안 다른 아바타는 대기 동작을 계속한다(스튜디오의 대본에서는 지시 줄 동안 다른 아바타는 아무것도 하지 않는다).
- 끝까지 유지하는 지시는 시선·고개만 유지한다. 표정이 있는 지시에 `"until released"`를 주면 스튜디오처럼 제 길이만큼만 한다.
- 메시지 합치기는 말풍선의 글자 수를 묶음 시작에 모두 보인 것으로 준다(`said`가 묶음의 마지막 메시지를 가리킨다). 합친 연기는 「한꺼번에 표시」처럼 강한 문장·마지막 문장 위주로 줄이므로, 가운데 메시지는 연기에 드러나지 않을 수 있다.

- 든 아이템: 엔진은 쉬는 자세에서는 든 아이템을 보이고, 손 몸짓 동안에는 숨긴다(프로젝트의 규칙). 스튜디오가 구운 연기 모션은 계획에 손 몸짓이 하나라도 있으면 대화 내내 그 아이템을 숨긴다(값이 없는 프레임을 0으로 채우기 때문이다). 엔진은 이를 따르지 않는다.
- 스튜디오 채팅 탭의 「중단」은 엔진과 같은 규칙을 파이썬으로 따로 만든 것이다(`pipeline/chat_interrupt.py`). 중단 뒤 깜빡임·눈 떨림의 타이밍은 엔진과 다르다(엔진은 중단할 때 눈 시드에 8을 더하고 실시간 대화의 규칙으로 놓는다). 섞는 간격도 다르다(스튜디오는 30fps 프레임마다, 엔진은 그리는 순간마다). 스튜디오는 연기 내내 숨기던 든 아이템을 섞는 동안 다시 보인다.
- 효과의 모양은 정확한 시각에 바뀌고, 투명도만 30 fps 프레임 사이를 잇는다.
- 아이템의 보조 모션은 스튜디오와 시각이 같지 않다. 스튜디오는 연기(대본 하나)의 0초에서 시작하고 한 번만 하는 것을 그 처음에 한 번 하며, 엔진은 앱 시계로 돌고 한 번만 하는 것을 대사마다 한다(사용자가 정한 것). 스튜디오는 연기의 어딘가에서 감정 모션이 귀 뼈를 움직이면 그 연기 내내 보조 모션의 귀 까딱임을 하지 않고, 엔진은 클립이 움직이는 동안만 클립을 따른다. 값은 같은 표(30fps 프레임 사이는 직선으로 잇는다)에서 온다.
- 헤어는 시선 다이얼(`setLook`)과 팔·다리 다이얼에 반응하지 않는다. 헤어는 계획이나 모션의 고개 움직임으로만 계산하고, 다이얼은 그 뒤에 더해진다.
- 연기 중의 헤어는 파이썬과 최대 2.6e-3 px 다르다(정해진 모션은 2.9e-5 px). 엔진의 연기가 묶음의 소수 5자리 연기 데이터로 계산되어 `root`(몸 기울기·숨·들썩임)가 파이썬과 5e-6까지 다르고, 발쪽의 기준점에서 머리까지 그 차이가 커진다. 파이썬에서 고개 값을 같은 자리로 반올림하면 2.7e-3 px 움직인다. 묶음 파일을 바꾸지 않으려고 그대로 두었다(시험 허용치 3e-3 px).
- 연기 계획의 헤어는 나중 시각으로 크게 넘길 때 그 사이를 모두 계산한다. 60초 대기 계획을 끝까지 한 번에 넘기면 맥 release에서 25 ms(300초면 약 125 ms로 추정)다. 프레임마다 재생하면 프레임당 0.035 ms다. 계획의 고개를 프레임마다 얼굴 규칙 전체로 계산하는 몫이 대부분이다. 이렇게 멀리 넘기는 일은 대화 중에 새 엔진이 계획을 받을 때(파츠를 바꿔 엔진을 다시 만들 때)만 생긴다. 서비스는 대화 중에 파츠를 바꾸지 않고, 파츠가 바뀌면 처음부터 다시 만든 뒤 시작한다(만드는 동안은 서비스가 로딩으로 보인다). 그래서 고치지 않았다(2026-12-09 결정). 정해진 모션은 가장 긴 것이 4초라 문제가 없다. 메모리는 계획 길이와 상관없다: 스프링이 아직 읽을 머리 행렬(기준 뼈마다 몇 개)과 마지막 두 프레임의 컨트롤만 둔다. 지난 프레임의 스프링 값은 뒤로 `seek`할 때 쓰므로 프레임마다 남는다(점 하나에 프레임당 32바이트).
- `shared.json`이 클립과 규칙 때문에 커졌다: 14 KB에서 약 1.0 MB(gzip 약 150 KB)가 됐다. 앱은 처음 한 번 받는다.
- 계획의 값에는 한계가 있다. 키·펄스 값과 숨쉬기 진폭은 절댓값 1e6 이하, 몸짓 `size`는 0~4, 키는 20만 개, 클립(몸짓·마크·효과)과 대사는 각 1만 개까지다. 넘으면 읽을 때 거절한다.
- 캔버스는 4096×4096 픽셀(RGBA 약 64 MB)까지만 그린다. 넘으면 그리지 않는다(`render`는 빈 결과, `renderInto`는 `false`).
- 이모지만 있는 메시지 뒤에서는 두 아바타의 시간표가 0.4초 벌어진다. 파이썬 연기자가 그렇게 만들고(말하는 쪽은 줄이 끝난 0.4초 뒤부터, 듣는 쪽은 줄이 끝난 시각부터 이어간다), 엔진은 같게 재현한다. 스튜디오도 같다. 기준 대화 `rule-emoji-only`에서 첫 줄은 나의 계획에서 3.15초, 상대의 계획에서 3.55초에 시작한다. 듣는 쪽의 끄덕임이 0.4초 늦다. `lines()`와 `said`의 시각은 말하는 쪽 계획의 시각이다.
- 도착 시각(`at`)을 주고 받는 대화는 같은 글을 스튜디오가 처음부터 계획한 것과 완전히 같지 않다. 새로 온 줄이 이미 놓인 것에 양보하므로(깜빡임이 놓이는 순서, 시작 여유 등) 깜빡임 타이밍이 조금 다르고, 상대 아바타는 나와 다른 눈 시드를 써서(스튜디오는 둘이 같은 시드) 깜빡임과 눈 떨림이 같은 순간에 일어나지 않는다. 아직 메시지가 없는 빈 대화는 이 시드를 쓰므로 그 계획이 `perform_chat`의 빈 계획(쉴 때의 숨과 눈)과 다르다. 참가자를 나와 상대 둘로 고정하므로 한 사람만 말하는 대화도 원리상 스튜디오와 다를 수 있다(`at` 없이 준 기준 대화 3개에서는 차이가 없었다). 두 사람이 모두 말하고 `at` 없이 준 대화는, 끝을 미루는 마지막 구간(계획의 끝에서 약 0.8초 앞부터)을 빼고 스튜디오와 같다.
- 갈아타는 0.2초 동안 다른 부분의 모양을 따라가는 부분(`follow`)이 모양을 못 따라가는 일은 생기지 않는다. 따라가는 부분은 `tongue`(입 모양이 항목을 가진 계획에서는 자기 항목도 항상 가진다)와 `teeth`(자기 항목을 갖지 않는다) 둘뿐이기 때문이다.
- 메시지를 받은 뒤 계획 만들기가 실패하면 메시지는 목록에 보이지만, 다음에 성공하는 계획부터 연기된다(예제는 30초마다 다시 계획하므로 최대 30초 뒤).
- 두 계획이 정말 다를 때 갈아타는 0.2초 동안, 두 계획 중 한쪽에서만 켜진 층(예: 팔의 앞 사본)은 반투명으로 섞인다. 켜짐과 꺼짐이 한 프레임에 튀는 것보다 낫다고 보고 그렇게 했다.
- 쉬지 않고 오가는 대화(다음 메시지가 줄이 끝나고 약 3.1초 안에 온다)는 쉬는 중에 접히지 않아서 접히지 않은 줄이 강제 접기(1,200초)까지 쌓인다. 이때 줄은 최대 160개이고, 메시지 하나가 맥 release에서 기본 말 빠르기로 98 ms, 초당 40음절로 170 ms까지 걸렸다(최종 점검에서 잼. 폰은 몇 배 느릴 수 있다). 강제 접기는 20분에 한 번 말하던 줄을 자르고, 그 순간 입 모양이 열려 있었다면 한 프레임에 2.0 px, 0.93°, 크기 0.0022, 모양 0.75만큼 바뀐다(앱이 0.2초 섞어서 가린다. 이 값은 최종 코드에서 `a_chat_that_never_rests_is_folded_with_what_waits`로 다시 쟀다). 접은 직후에는 이어받은 첫 줄이 시작할 때까지 `said(now)`가 비어 있다.
- 메시지가 연기하는 속도보다 빨리 오면 이미 계획한 줄이 새 메시지보다 300초 넘게 뒤에 끝나는 순간부터 `say`가 거절한다. 저절로 건너뛰지 않는다(앱이 `interrupt`로 연기를 중단할 수 있다). 강제 접기를 일으키는 메시지는 접고 난 뒤 남은 줄로 밀림을 재므로 접기 때문에 거절되지는 않는다.
- 도착 시각을 앱 시계보다 앞서 주면 되돌릴 수 없다(원점이 거기로 옮겨 가고, 이후 메시지는 줄을 서다가 거절된다). 새 `Chat`을 만들어야 한다.
- 사용자가 친 대괄호는 태그로 읽힌다(스튜디오와 같다). 읽을 수 없는 태그가 든 메시지는 거절되고, 읽을 수 있는 태그는 글에서 빠진다. 대괄호를 그냥 글자로 보여야 하는지는 정해지지 않았다. 앱이 정해야 하고, 엔진을 바꿀지도 결정할 일이다.
- 스튜디오(파이썬)는 문장을 줄여 연기하는데 그 문장에 말할 음절이 하나도 없으면 오류를 낸다(`pipeline/acting.py` 1862행, `IndexError`). 예를 들어 온점 뒤에 ㅠ가 30개 이상 이어진 글, 긴 글 끝의 계좌번호, 엔진이 음절로 세지 않는 글자로만 된 긴 문장(일본어·중국어·러시아어 70자 안팎 이상)이다. 엔진은 이런 메시지를 거절하지 않고 연기한다. 그 문장은 줄여 연기하는 몫의 시간만큼 입을 다문 채 지나간다. 스튜디오의 파이썬을 고칠지는 결정할 일이다.
- 깜빡임을 정하는 문턱 일부는 `powf`로 계산한다(문장 끝의 깜빡임 확률 등). 다른 플랫폼의 수학 라이브러리에서는 이론상 깜빡임 하나가 달라질 수 있다. 맥과 웹은 도착 시각 없이 `now = 0`에서 계획한 대화 33개의 계획 숫자 137,492개가 비트까지 같았고, 달라진 것은 보지 못했다. iOS·Android의 계획은 맥과 비교하지 않았다.
- 모델 판정은 iOS 예제에서만 돈다. 엔진 코어는 모델을 돌리지 않고, Android와 웹에는 모델 실행기가 없다. 판정은 앱이 `labelsJson`으로 넘긴다.
- 모델로 판정하는 일에서 소유자가 알아야 하거나 정할 것:
  - 시뮬레이터의 판정은 GPU보다 느리고(메시지당 0.5초쯤, 맥 GPU는 0.17초) 스튜디오와 다를 수 있다. CPU 계산이 달라서 확신이 최대 0.07쯤 다르고, 0.5 근처의 문장은 다른 쪽으로 가며, 드물게 답의 단계 숫자까지 다르다. 시뮬레이터는 흐름이 도는지만 증명하고 문장을 얼마나 세게 연기하는지는 기기가 보여 준다.
  - 확신이 문턱(`FACE_MIN_P`, 0.5) 근처인 문장은 기기의 GPU에 따라 문턱의 다른 쪽으로 갈 수 있다. 맥 GPU는 기록한 답 60개와 비트까지 같았지만 아이폰의 GPU 답은 스튜디오와 비교하지 않았다. 폰의 `labels:` 줄을 같은 글의 스튜디오 라벨과 견주는 것이 그 방법이다.
  - 스튜디오의 서버(Homebrew의 llama.cpp)를 올리면 고정한 커밋과 기록한 답이 낡는다. 기록(`tools/record_judge.py`)과 고정(`build-llama-apple.sh`)을 같이 바꿔야 하고, 패키지 시험이 둘이 다르면 알려 준다.
  - 메시지가 판정보다 빨리 오면 차례로 기다린다. 저절로 건너뛰지 않고(앱이 `interrupt`로 중단할 수 있다), 밀림은 대화의 300초 한도가 받는다.
  - 모델 파일(1.3 GB) 배포(내려받기, 버전 관리), 작은 기기의 메모리, 발열과 배터리는 다루지 않았다. 폰에서 메모리, 발열, 배터리를 재지 않았다.
  - v4 형식에는 듣는 쪽 반응이 없어서 모델로 판정한 대화의 듣는 쪽은 단어 규칙의 반응만 쓴다.
  - 모델이 없거나 읽는 중이거나 실패했거나 스위치를 끄면 유해 표현을 거르지 않는다(스튜디오가 모델 없이 도는 것과 같다). 소유자가 정한 정책이고, 반대로 모델이 없을 때 모든 메시지를 가리게 바꿀 수 있다.
  - 답에 유해 표현 줄이 있으면 형식이 깨졌어도 가린다. 스튜디오의 파이썬보다 엄격하다. 모델이 그 줄을 이상하게 쓰면 무해한 메시지가 가려질 수 있다.
  - 엔진은 모델 실행기에 줄 큰 토큰 예산 `runTokens`를 요청에 담아 주고, 모델 패키지는 답이 예산에서 잘렸는지를 `Generated.finished`로 알려 준다. 끝나지 않은 답의 메시지를 연기하지 않는 것은 앱이 할 일이다. 예제는 그렇게 한다. `runTokens` 대신 `maxTokens`를 쓰거나 `finished`를 보지 않는 앱에는 스튜디오와 같은 구멍이 있다. 스튜디오의 파이썬은 `12 + 8 × 문장 수`토큰에서 답을 자르고, 잘린 답의 분류 줄이 중간에서 끊기면 유해한 메시지를 연기할 수 있다(토큰을 세서 찾은 구멍이고 실제 메시지로 재현하지는 못했다). 이 예산(`pipeline/chat_classify.py`), 처리하지 않은 `exp` 오버플로, 숫자로 읽을 수 없는 문자의 `int()` 오류는 스튜디오에서 모두 단어 규칙으로 끝난다. 파이썬을 고칠지는 소유자가 정한다.
  - 한 메시지는 문장 8개까지만 판정하고 그 뒤의 문장은 모델에게 묻지 않는다(파이썬과 같다).
  - 이모지 2,000개처럼 아주 긴 메시지는 모델의 컨텍스트에 들어가지 않아 연기되지 않는다. 그 메시지가 앞 대화의 마지막 3개에 있는 동안 다음 메시지들도 같은 이유로 연기되지 않는다.
  - 연기 모델이 폰에서 스튜디오와 같은 판정을 하는지는 이 저장소에서 확인하지 못했다. 맥 GPU의 비교만 있다.
  - 예제의 빌드 후 스크립트는 모델 파일이 진짜인지를 파일 크기로 정하는데 심볼릭 링크를 따라가지 않는다. 모델 경로가 심볼릭 링크이면 Git LFS 포인터로 보고 모델 없이 앱을 만든다. 진짜 파일이나 하드 링크 복사본을 쓴다.
  - 예제에서 말풍선 아래의 라벨은 지금 말하는 줄에 자기 라벨이 없으면(예: 스위치를 끈 채 재생하는 샘플 중에 직접 친 메시지가 판정되는 경우) 마지막으로 판정한 메시지의 것이어서 다른 메시지의 라벨일 수 있다.
  - 앱이 화면을 떠날 때 판정을 멈추고 돌아와 다시 판정하는 동작은 시뮬레이터에서 흐름만 보았다. GPU 일을 백그라운드에서 하면 오류가 나거나 앱이 종료될 수 있어서 멈추게 했지만 기기에서 확인하지 못했다. 코드 서명이 걸린 기기 빌드에 모델을 넣는 것도 확인하지 못했다(소유자가 아이폰에서 해 볼 일이다).
  - 판정이 느린 기기에서는 판정 시간 가운데 1초를 넘는 만큼 말이 늦어진다.
  - 기록한 답과 스크립트(`tools/record_judge.py`, `engine/fixtures/judge_recorded.json`)에는 유해 표현을 걸러 내는지 보는 시험용 글 세 개가 들어 있다. 이 저장소의 대화 데이터에 유해 표현 분류가 없어서 다른 저장소의 학습 데이터에서 옮겼다.
  - `engine/build/`에는 llama.cpp를 빌드하고 비교한 로컬 파일이 수 GB 있을 수 있다(약 10 GB까지 났다). 스크립트가 필요로 하는 것은 `engine/build/llama.cpp`뿐이고 없으면 다시 내려받으니 지워도 된다.
  - 시뮬레이터에서 `xcodebuild test`가 시험 실패 뒤 한동안 끝나지 않을 수 있다. 진단 수집 때문일 가능성이 크고, 스크립트로 돌릴 때는 `-collect-test-diagnostics never`를 준다.
- 예제 앱에서 사람이 눌러 보지 않은 것: 키보드와 한글 조합(조합 중인 글자를 쓰자마자 보내기), 보내기 버튼, 샘플 선택(spinner·picker), 「다시」 버튼, 「한꺼번에 표시」 체크, 화면 회전, `Refused`가 입력창에 글을 남기는 경로는 코드를 읽어서만 확인했다. 자동 시연(autodemo)은 입력창을 거치지 않는다. 웹 페이지는 헤드리스 Chrome으로 `ready`와 첫 계획만 봤고 실제 브라우저에서 프레임이 도는 것은 본 적이 없다(나머지는 가짜 시계로 도는 Node 시험이다). iOS·Android에서 계획이나 갈아타기가 실패하는 경로는 읽기만 했고, 실제로 실패를 일으켜 본 것은 웹뿐이다. 각 예제의 확인 목록은 사람이 기기와 브라우저에서 해 볼 일이다.
