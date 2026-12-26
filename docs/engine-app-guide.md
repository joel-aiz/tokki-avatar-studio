# 아바타 엔진 앱 적용 가이드 (iOS · Android)

앱에서 아바타 엔진을 쓰는 사람을 위한 문서다. 어떤 상황에서 무엇을 부르는지, 패키지를 새로 받았을 때 무엇을 고쳐야 하는지를 적는다.
엔진 내부의 규칙과 검증 방법은 저장소의 `engine/README.md`에 있고, 이 문서는 앱 코드에서 필요한 것만 다룬다.

| 엔진·묶음의 변경 가운데 이 문서가 반영한 마지막 커밋 | 날짜 |
|---|---|
| `88a1884` (`88a18843330170965e8733b74e7c80b28f56f316`, 브랜치 `main`) | 2026-12-27 00:13 |

받은 패키지의 `package.json`에 적힌 커밋이 이 커밋보다 앞이면 이 문서의 일부가 그 패키지에 없을 수 있고, 뒤면 이 문서가 낡았을 수 있다.
엔진이나 묶음을 고쳐 이 문서를 고칠 때마다 이 칸의 해시와 날짜도 함께 바꾼다.

- 코드 예는 Swift 위주이고, Kotlin에서 다른 점은 따로 적는다. 함수 이름은 Swift `engine.playBlended(performance:blend:)` ↔
  Kotlin `engine.playBlended(performance, blend)`처럼 인자 이름만 다르다.
- 엔진을 고쳐서 앱이 따라 바꿔야 할 것이 생기면 맨 아래 「바뀐 것과 앱이 할 일」에 한 줄씩 더한다. 패키지를 새로 받으면 그 표부터 본다.

## 1. 받는 것

스튜디오의 「릴리즈」 탭(예전 「패키지」 탭)의 「엔진 빌드」로 만든 폴더 하나(`build/engine_package/`)를 받는다.

| 경로 | 내용 | 쓰는 곳 |
|---|---|---|
| `ios/AvatarEngine/` | Swift 패키지(엔진). iOS 15 이상 | Xcode에서 로컬 패키지로 추가 |
| `ios/ActingModel/` | Swift 패키지(연기 모델 실행기, llama.cpp). iOS 16.4 이상. 패키지를 만들 때 「iOS에서 연기 모델 사용」을 켰을 때만 있다 | 메시지를 모델로 판정할 때만 추가 |
| `ios/models/gemma4-e2b-Q6_K-p4-v82k.gguf`, `ios/models/acting-gemma-c3e2-f16.gguf` | 연기 모델 파일 두 개: Gemma 4 베이스(2.09 GB)와 그 위에 얹는 연기 어댑터(48 MB). 「모델 파일 포함」을 켰을 때만 있다 | 앱에 넣거나 앱이 따로 내려받는다. 둘 다 있어야 돈다 |
| `ios/bundle/`, `android/bundle/` | 엔진이 읽는 데이터(아이템 그림·뼈·연기 규칙). `v2/`에는 파츠 v2의 공용 파일과 아이템 파일. 두 폴더의 내용은 같다 | 앱 자원으로 넣는다 |
| `android/jniLibs/` | `libavatar_ffi.so` (arm64-v8a, armeabi-v7a, x86_64) | `app/src/main/jniLibs/` |
| `android/java/uniffi/avatar_ffi/avatar_ffi.kt` | Kotlin 바인딩 | 소스 폴더에 복사 |
| `package.json` | 만든 시각, 커밋, 아이템 수, 파일 크기 | 어떤 버전을 받았는지 확인 |
| `engine-app-guide.md` | 이 문서(패키지를 만든 때의 것) | 패키지를 받으면 「바뀐 것과 앱이 할 일」부터 본다 |

Android는 `net.java.dev.jna:jna:5.15.0@aar` 의존성이 필요하다(예제 앱은 minSdk 24, compileSdk 34).

**엔진(코드)과 묶음(데이터)은 항상 같은 패키지의 것을 함께 쓴다.** 연기 규칙의 값이 묶음에 들어 있어서, 한쪽만 바꾸면 엔진이 묶음을 읽지
못하거나(형식 오류) 연기가 달라진다.

## 2. 기본 개념

| 이름 | 무엇 | 몇 개 |
|---|---|---|
| `AvatarBundle` | 묶음 폴더의 파일을 읽은 것 | 앱에 하나. 엔진들이 나눠 쓴다 |
| `AvatarEngine` | 아바타 한 명. 조합(입은 아이템)을 받아 조립하고, 주어진 순간을 그린다 | 화면의 아바타마다 하나 |
| `Chat` | 대화 하나. 메시지를 받아 두 아바타(나·상대)의 연기 계획을 만든다 | 채팅방마다 하나 |
| `Performance` | 연기 계획. `Chat`이 만들어 주고 엔진이 재생한다 | 메시지마다 한 쌍이 새로 나온다 |

지켜야 할 원칙 두 가지.

- **시계는 앱이 가진다.** 엔진에는 타이머가 없다. 채팅방을 연 뒤 계속 흐르는 시각 하나(초, `Double`)를 `say`·`plans`·`seek`·`said`·`interrupt`에
  똑같이 준다. 이 시각은 되돌리지 않는다. 같은 시각을 두 엔진에 주면 두 아바타가 맞물린다.
- **계획을 새로 받으면 섞어서 갈아탄다.** `playBlended`는 지금 그리던 순간에서 새 계획으로 넘어가며 정해 준 시간 동안 이전 값과 섞는다.
  그래서 메시지가 연기 도중에 와도 튀지 않는다.

## 3. 상황별 사용법

| 상황 | 부르는 것 |
|---|---|
| 앱을 켤 때 | `AvatarBundle(files:)` 한 번 |
| 앱을 켤 때 (iOS, GPU로 그리기) | `GpuContext()` 한 번. 던지면 GPU 없이 `renderInto`로 그린다 |
| 아바타를 화면에 올릴 때 | `AvatarEngine(bundle:selection:)` → 매 프레임 `renderInto`. iOS에서 GPU가 있으면 그 뷰의 `CAMetalLayer`에 `GpuSurface`를 만들고 매 프레임 `draw(engine:)` |
| 입은 아이템을 바꿨을 때 | 새 `AvatarEngine`을 만든다 |
| 채팅방에 들어갈 때 | `Chat(bundle:…)` → `plans(now:)` → 두 엔진에 `play` |
| 메시지가 오거나 보냈을 때 | `say` → `plans(now:)` → 두 엔진에 `playBlended(…, blend: 0.2)` |
| 아무 일도 없을 때(대기) | 30초마다 `plans(now:)` → `playBlended(…, blend: 0.2)` (둘러보기 같은 대기 동작은 엔진이 스스로 넣는다) |
| 화면에 이벤트가 생겼을 때(상대가 입력 중, 알림 등) | `directPreset(who:id:at:)` → `plans(now:)` → `playBlended(…, blend: 0.2)` |
| 상대가 입력을 멈췄을 때(보내지 않고) | `release(who:at:)` → 참이면 `plans(now:)` → `playBlended(…, blend: 0.2)` |
| 매 프레임 | 두 엔진에 `seek(seconds: now)` → `renderInto` (GPU: `surface.draw(engine:)`) |
| 말풍선을 그릴 때 | `chat.lines()`, `chat.said(now:)` |
| 연기를 멈추고 대기로 넘길 때 | `chat.interrupt(now:)` → 참이면 `plans(now:)` → `playBlended(…, blend: chat.interruptBlend())` |
| 아바타가 어느 쪽을 보게 할 때 | `engine.setLook(x:y:head:)` + 매 프레임 `tick(dt:)` |
| 앱이 백그라운드로 갈 때 | 시계를 멈춘다. 모델 판정 중이면 취소한다. GPU로 그리면 `draw`를 부르지 않는다 |
| 채팅방을 나갈 때 | `Chat`과 계획을 놓는다(Kotlin은 `close()`) |

### 3.1 묶음 읽기 (앱을 켤 때 한 번)

묶음 폴더의 `.json` 파일을 모두 읽어 「폴더 기준 상대 경로 → 내용」 맵으로 준다(`shared.json`, `catalog.json`, `manifest.json`,
`items/top/top003.json` …).

```swift
import AvatarEngine

let root = Bundle.main.url(forResource: "bundle", withExtension: nil)!
var files: [String: Data] = [:]
for name in try FileManager.default.subpathsOfDirectory(atPath: root.path) where name.hasSuffix(".json") {
    files[name] = try Data(contentsOf: root.appendingPathComponent(name))
}
let bundle = try AvatarBundle(files: files)
```

```kotlin
// assets/bundle 아래를 돌며 "items/top/top003.json" 같은 상대 경로로 모은다
fun bundleFiles(dir: String = "bundle", base: String = ""): Map<String, ByteArray> =
    assets.list(dir)!!.flatMap { name ->
        val path = "$dir/$name"
        val key = if (base.isEmpty()) name else "$base/$name"
        if (assets.list(path)!!.isEmpty()) listOf(key to assets.open(path).use { it.readBytes() })
        else bundleFiles(path, key).toList()
    }.toMap()

val bundle = AvatarBundle(bundleFiles())
```

- 카탈로그 전체 묶음은 16 MB쯤이다(아이템 376개). 맥에서 읽는 데 0.1초 안쪽이었고 폰에서는 재지 않았다. 메인 스레드가 아닌 곳에서 읽는다.
- 아이템 파일이 일부 없어도 묶음은 읽힌다. 앱이 아이템을 하나씩 내려받는 쓰임을 위한 것이다. 없는 아이템은 엔진이 빼고 그리고
  `engine.missing()`에 `슬롯/id`로 알려 준다.

### 3.2 아바타 한 명 그리기

조합은 「슬롯 → 아이템 id」 맵이다.

```swift
let engine = try AvatarEngine(bundle: bundle, selection: [
    "faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001",
])
if !engine.missing().isEmpty { /* 묶음이 모르는 아이템: 앱의 카탈로그가 묶음보다 새롭다 */ }
```

- 슬롯 이름은 `catalog.json`의 `slots`에 있는 그대로다: `faceexpression`, `hair`, `top`, `bottom`, `setup`, `shoes`, `socks`, `headwear`,
  `headitem`, `faceitem`, `facedeco`, `beard`, `spitem`, `bditem`, `bddeco`, `emoji`, 그리고 색을 고르는 `…_palette`.
- 조합에 슬롯 키가 **없으면** 카탈로그의 기본 아이템을 쓴다. 값이 **빈 문자열**이면 그 슬롯을 비운다. 앱의 조합에서 「없음」은 빈 문자열로 넘긴다.

그림은 앱이 잡아 둔 메모리에 엔진이 바로 그린다(`renderInto`). 버퍼는 한 번만 잡는다.

```swift
final class Face {
    let engine: AvatarEngine
    let width: UInt32 = 545, height: UInt32 = 763          // 예제가 쓰는 크기
    private let pixels: UnsafeMutableRawPointer
    private let canvas: CGContext?
    private var byteCount: Int { Int(width) * Int(height) * 4 }

    init(engine: AvatarEngine) {
        self.engine = engine
        pixels = UnsafeMutableRawPointer.allocate(byteCount: Int(width) * Int(height) * 4, alignment: 16)
        canvas = CGContext(data: pixels, width: Int(width), height: Int(height), bitsPerComponent: 8,
                           bytesPerRow: Int(width) * 4, space: CGColorSpaceCreateDeviceRGB(),
                           bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    }
    deinit { pixels.deallocate() }

    func draw(at now: Double) -> CGImage? {
        engine.seek(seconds: now)
        let drawn = engine.renderInto(address: UInt64(UInt(bitPattern: pixels)), length: UInt64(byteCount),
                                      width: width, height: height)
        return drawn ? canvas?.makeImage() : nil
    }
}
```

```kotlin
val pixels: ByteBuffer = ByteBuffer.allocateDirect(W * H * 4)             // 한 번만 잡는다
val address = Pointer.nativeValue(Native.getDirectBufferPointer(pixels)).toULong()   // JNA

fun show(now: Double) {
    engine.seek(now)
    if (engine.renderInto(address, pixels.capacity().toULong(), W.toUInt(), H.toUInt())) {
        pixels.rewind()
        bitmap.copyPixelsFromBuffer(pixels)                               // ARGB_8888 Bitmap
        view.setImageBitmap(bitmap)
    }
}
```

- 버퍼는 `width × height × 4`바이트, RGBA다. 길이가 맞지 않거나 크기가 4096×4096을 넘으면 `false`를 돌려주고 그리지 않는다.
- **버퍼의 주소는 엔진이 확인할 수 없다.** 호출이 끝날 때까지 살아 있어야 하고 그동안 다른 곳에서 쓰면 안 된다. 주소가 틀리면 앱의 메모리가 깨진다.
- 앱 화면 위에 아바타만 올리려면 `engine.setTransparent(on: true)`를 한 번 부른다. 배경을 채우지 않고, 버퍼는 premultiplied RGBA가 된다
  (iOS는 `CGImageAlphaInfo.premultipliedLast` 그대로 읽으면 된다).
- `render(width:height:)`는 프레임을 복사해서 돌려준다(한 장에 약 1.6 MB). 썸네일처럼 한 장만 뽑을 때 쓰고, 매 프레임에는 쓰지 않는다.
- 두 아바타를 그리는 데 시뮬레이터에서 프레임당 약 2 ms, 아이폰 14 Pro에서 한 아바타가 약 2.2 ms였다.

#### GPU로 그리기 (iOS)

Metal이 되는 기기에서는 엔진이 뷰의 `CAMetalLayer`에 바로 그린다. 복사가 없고, 화면 픽셀 크기로 그려도 CPU보다 가볍다. CPU 그리기는
그대로 남겨 둔다. GPU가 없거나 실패하면 그 자리에서 `renderInto`로 돌아간다.

```swift
// 앱을 켤 때 한 번. 기기 하나에 하나를 두 아바타가 나눠 쓴다
let gpu: GpuContext? = try? GpuContext()              // nil: GPU 없음 → renderInto

// 아바타 뷰: 레이어가 CAMetalLayer인 UIView
final class AvatarLayerView: UIView {
    override class var layerClass: AnyClass { CAMetalLayer.self }
    var surface: GpuSurface?
    override func layoutSubviews() {
        super.layoutSubviews()
        let layer = self.layer as! CAMetalLayer
        layer.contentsScale = window?.screen.scale ?? UIScreen.main.scale
        let size = CGSize(width: (bounds.width * layer.contentsScale).rounded(), height: (bounds.height * layer.contentsScale).rounded())
        guard size.width >= 1, size.height >= 1, let gpu else { return }
        layer.drawableSize = size
        do {
            if let surface { try surface.resize(width: UInt32(size.width), height: UInt32(size.height)) } else {
                let address = UInt64(UInt(bitPattern: Unmanaged.passUnretained(layer).toOpaque()))
                surface = try GpuSurface(context: gpu, layer: address, width: UInt32(size.width), height: UInt32(size.height))
            }
        } catch { /* GPU를 쓸 수 없다: 이 아바타는 renderInto로 그린다 */ }
    }
}

// 매 프레임 (앱이 포그라운드일 때만). seek는 메인 스레드, 그리기는 그리기 스레드에서
let renderQueue = DispatchQueue(label: "avatar.gpu-frames", qos: .userInteractive)
var rendering = false                                   // 메인 스레드에서만 읽고 쓴다

engine.seek(seconds: now)
if !rendering, let surface = view.surface {
    rendering = true
    renderQueue.async {
        let result = Result { try surface.draw(engine: engine) }   // 참: 그려서 보임, 거짓: 레이어가 받지 못함
        DispatchQueue.main.async {
            rendering = false
            if case .failure = result { /* MobileError.Gpu: surface를 버리고 이 뒤로는 renderInto로 그린다 */ }
        }
    }
}
// 앱이 포그라운드를 떠날 때: renderQueue.sync {} (그리던 프레임이 끝난 뒤로는 GPU 작업이 없다)
```

- **`draw`는 메인 스레드 밖(그리기 스레드)에서 부른다.** 레이어의 다음 그림 자리(drawable)를 받는 데 화면을 기다린다. iPhone 14 Pro에서
  메인 스레드에서 부르면 1초 걸러 한 번씩, 그 1초 동안 매 프레임 약 14 ms씩 UI가 멈췄다. 그리기 스레드에서는 메인 스레드 0 ms, 초당
  60프레임을 모두 보였다. 앞 프레임이 아직 그려지는 중이면 그 프레임은 건너뛴다.
- 그림은 레이어 크기에 맞춰 가운데에 놓인다(CPU의 `renderInto`와 같은 맞춤). `drawableSize`는 화면 픽셀로 두고, 바뀌면 `resize`한다.
- `engine.setTransparent(on: true)`를 부르면 surface가 레이어도 투명으로 바꾼다. 따로 할 일은 없다.
- surface는 레이어를 붙잡아 둔다. 뷰를 치울 때 surface도 놓는다. 다른 뷰(새 레이어)에는 새 surface를 만든다.
- **포그라운드가 아닐 때(비활성·백그라운드)는 `draw`를 부르지 않는다.** iOS는 백그라운드의 GPU 작업을 거절한다.
- **연기 모델(`ActingModel`)이 GPU에서 도는 동안은 CPU(`renderInto`)로 그린다.** iPhone 14 Pro에서 판정 중 GPU로 그리면 프레임이 최대
  28 ms로 늘어 빠지고 판정도 5~20% 느려졌다. CPU는 최대 5.3 ms였다. CPU 그림을 레이어 위에 덮었다가, 모델이 끝난 뒤 GPU 프레임이
  두 번 보이면 걷는다. 그동안 CPU는 레이어와 같은 픽셀 크기로 그린다(바뀔 때 선명도가 같게).
- 예제(`engine/apple/Example`의 `Face.swift`, `Stage.swift`)가 이 방식이다. 「CPU로 그리기」 스위치로 두 방식을 번갈아 볼 수 있다.
- GPU를 넣은 엔진은 앱 실행 파일을 약 5.2 MB 키운다. Android는 아직 GPU로 그리지 않는다(`GpuContext()`가 언제나 던진다).

대화가 없는 화면(꾸미기 등)에서는 재생할 계획이 없으므로 `seek` 대신 다이얼을 쓴다.

```swift
try engine.setFeeling(name: "joy", value: 0.8)   // 감정 표정(묶음에 있는 이름)
engine.setLook(x: 0.3, y: 0, head: 1)            // 시선
engine.snap()                                    // 넣은 값으로 바로. 부드럽게 따라가게 하려면 매 프레임 tick(dt:)
```

값을 넣는 것만으로는 그림이 바뀌지 않는다. `snap()`이나 `tick(dt:)`을 불러야 따라온다.

### 3.3 입은 아이템을 바꿨을 때

엔진의 조합은 만들 때 정해지고 바꾸는 함수는 없다. **새 `AvatarEngine`을 만들어 바꿔 끼운다.** 조립은 맥에서 아바타 하나에 1 ms 안쪽이었다.
대화 중이었다면 새 엔진에 `chat.plans(now:)`로 받은 계획을 `play`하고 `seek(seconds: now)`를 한다(예제 앱에는 없는 흐름이라 직접 돌려 보지는
않았다).

**파츠 v2 옷 입히기.** v2 옷은 `selection`에 넣지 않고 엔진에 입힌다. 얼굴 · 헤어 · 모자 · 안경 · 등과 손의 아이템은 `selection`의 것을 그대로 쓰고, 옷과 몸만 바뀐다.

```swift
let kit = try V2Kit(file: Data(contentsOf: bundleURL.appendingPathComponent("v2/kit.json")))   // 앱을 켤 때 한 번. 모든 아바타가 함께 쓴다
let body = try WornBody(kit: kit, items: [topFile, bottomFile, shoesFile])                      // 옷을 바꿀 때마다. 파일은 v2/items/<아이템>.json
engine.wear(body: body)                                                                       // 재생 중이던 것은 멈춘다: playBlended로 계획을 다시 준다
engine.takeOff()                                                                              // selection의 v1 옷으로 돌아간다
```

- 주는 것: 상의 · 하의 · 신발 · 양말을 하나씩, 또는 일체형(`setup…`) 하나, 또는 특수 의상(`spitem…`) 하나. 순서는 상관없다. 같은 종류를 둘 주거나 파일이 깨졌으면 `Engine` 오류이고 입은 옷은 그대로다.
- 서버는 아이템 파일을 하나씩 내려 줄 수 있다. 새 옷은 그 파일만 받으면 된다. `kit.json`과 아이템은 같은 때 만든 것을 함께 쓴다.
- 같은 옷을 입은 아바타는 `WornBody` 하나를 함께 써도 된다.
- 입은 동안 `playMotion`(정해진 모션 하나 재생) · `motionNames` · `motionDuration`은 v2의 모션이고, 대화의 몸짓도 v2의 모션으로 움직인다.

### 3.4 채팅방에 들어갈 때

```swift
let chat = try Chat(bundle: bundle, rate: nil, atOnce: true, seed: chatSeed)
var now = 0.0                                    // 이 채팅방의 시계. 프레임마다 흐른 시간을 더한다

let plans = try chat.plans(now: now)             // 메시지가 없어도 받는다: 숨쉬고 깜빡이며 기다리는 계획
try meEngine.play(performance: plans.me)
try otherEngine.play(performance: plans.other)
```

- `seed`: 깜빡임과 눈 떨림의 리듬을 정한다. 채팅방마다 다른 값을 준다(방 id의 해시 등). 1, 2, 3 같은 작은 수를 차례로 주면 방끼리 리듬이 겹친다.
- `atOnce`: 메시지 글이 한꺼번에 뜨는 일반 채팅이면 `true`. 긴 메시지도 4초 안쪽으로 줄여 연기한다. `false`면 글을 말하는 속도대로 연기하고,
  긴 글 하나가 대화를 몇 분 붙잡을 수 있다.
- `rate`: 말 빠르기(음절/초). `nil`이면 연기자의 기본 빠르기다.

### 3.5 메시지가 오거나 보냈을 때

```swift
func onMessage(mine: Bool, text: String) throws {
    let number = try chat.say(who: mine ? .me : .other, text: text, at: now, labelsJson: nil)
    messages.append(Message(number: number, mine: mine, text: text))   // 지난 메시지 목록은 앱이 가진다
    try replan()
}

func replan() throws {
    let plans = try chat.plans(now: now)
    meEngine.seek(seconds: now)
    otherEngine.seek(seconds: now)
    try meEngine.playBlended(performance: plans.me, blend: 0.2)
    try otherEngine.playBlended(performance: plans.other, blend: 0.2)
    lastPlanAt = now
}
```

- 메시지는 도착한 뒤 1.1초(`chat.startMargin()`)부터 말하기 시작한다. 표정이 말보다 먼저 들어오기 때문이다. 앞 메시지를 연기하는 중이면
  그것이 끝난 뒤에 이어서 연기한다.
- `say`가 돌려주는 번호는 그 대화 안에서 이어지고 다시 쓰이지 않는다. 말풍선과 지난 메시지를 잇는 데 쓴다.
- 「한꺼번에 표시」(`atOnce: true`) 대화에서 같은 쪽 메시지가 앞 메시지의 연기가 시작되기 전에 또 오면, 엔진이 둘을 한 번의 연기로
  합친다(4초 안쪽으로 줄여서). 앱이 할 일은 없다. 합쳐진 메시지들은 `lines()`에서 같은 `start`·`end`를 갖고, 연기하는 동안 `said(now:)`는
  그 가운데 마지막 메시지를 가리키며 글 전체를 말한 것으로 준다. 앞의 메시지들도 그때부터 다 보여 주면 된다.
- Kotlin은 `playBlended` 뒤에 `plans.destroy()`를 부른다. 메시지마다 계획 한 쌍이 나오므로 닫지 않으면 메모리가 GC 때까지 남는다.
- 계획 만들기는 메시지당 몇 ms이지만 쉬지 않고 오가는 긴 대화에서는 맥에서도 100 ms 가까이 걸렸다(Android 에뮬레이터에서 312 ms).
  **`say`·`plans`는 메인 스레드가 아닌 계획 스레드 하나에서 차례로 부르고, 받은 계획을 메인 스레드에서 두 엔진에 `playBlended`로 준다.**
  `at`과 `now`는 메인 스레드의 시계에서 읽어 넘긴다. 계획을 기다리는 사이 새 대화를 열었으면 늦게 온 계획은 버린다(Kotlin은 `destroy()`).
  예제(`engine/apple/Example`의 `Stage.swift`, `engine/android`의 `MainActivity.kt`)가 이 방식이다.
- 계획을 만드는 동안에도 메인 스레드의 `lines()`, `said(now:)`, `startMargin()`, `interruptBlend()`는 기다리지 않는다. `lines()`와 `said`는
  마지막으로 바뀐 때(`say`, `plans`, `interrupt`, `direct`, `release`)의 내용을 준다.
- `Chat`과 `AvatarEngine`은 안에 잠금이 있어 다른 스레드에서 불러도 된다. Swift 6의 엄격한 동시성 검사에서는 앱이 `@unchecked Sendable`을
  붙여야 한다.

### 3.6 아무 일도 없을 때 (대기)

대기를 위해 따로 부르는 함수는 없다. 계획은 받은 시각에서 60초 뒤까지만 만들어지므로, **메시지가 없어도 30초마다 계획을 다시 받는다.**
그러면 아바타가 숨쉬고 깜빡이며 기다리고, 가끔 대기 동작(둘러보기, 상대 힐끗 보기, 위 보기, 갸웃, 끄덕 등 16가지 가운데 하나)을 한다. 두
아바타는 각자 고르므로 같은 순간에 같은 동작을 하지 않는다. 메시지가 오면 하던 대기 동작을 끊고 시선을 앞으로 돌린 뒤 연기한다. 긴
대화를 엔진이 정리하는 일도 이때 일어난다.

```swift
func frame(dt: Double) {
    now += min(dt, 0.1)                                   // 한 프레임에 0.1초까지만: 멈췄다 돌아와도 시계가 건너뛰지 않는다
    if now - lastPlanAt >= 30 { try? replan() }           // 실패하면 30초 뒤에 다시
    meImage = me.draw(at: now)
    otherImage = other.draw(at: now)
}
```

다시 받은 계획은 이미 재생한 부분이 앞 계획과 같아서 갈아탈 때 보이는 변화가 없다. 30초를 넘겨 60초까지 다시 받지 않으면 아바타가 계획의
마지막 프레임에서 멈춘다.

### 3.7 말풍선

```swift
let lines = chat.lines()                       // 지금 계획 안의 메시지들: number, mine, text, start, end
if let said = chat.said(now: now) {            // 지금 말하는 메시지. 메시지 사이에는 nil
    let line = lines.first { $0.number == said.line }
    // atOnce가 true면 line.text 전체를, false면 앞에서 said.chars 글자(코드 포인트)까지 보여 준다
}
```

- 말풍선의 글은 앱이 보낸 글이 아니라 `lines()`의 `text`를 쓴다. 엔진이 대괄호 태그를 뗀 글이고, 말한 글자 수도 그 글 기준이다.
- `lines()`는 지난 메시지 전부가 아니다. 긴 대화는 엔진이 앞부분을 정리하므로(쉬는 중에 600초가 지난 대화) 지난 메시지 목록은 앱이
  `say`가 돌려준 번호로 직접 가진다. `lines()`의 첫 번호보다 작은 번호의 메시지는 다 말한 것으로 보여 준다.

### 3.8 연기를 멈추고 대기로 넘기기 (연기 중단)

말하던 메시지를 그 자리에서 끊고, 줄 서 있던 메시지는 연기하지 않은 채 두 아바타를 쉬는 얼굴·쉬는 자세로 넘긴다.

쓰는 때: 사용자가 연기를 건너뛸 때, 밀린 메시지가 많아 지금 것만 보여 주고 싶을 때, 화면에 다른 것(팝업·전환)이 떠서 아바타를 가만히 두고
싶을 때, 긴 글(`atOnce`가 `false`인 대화)이 대화를 붙잡고 있을 때.

```swift
if try chat.interrupt(now: now) {              // 참: 대화가 바뀌었다
    let plans = try chat.plans(now: now)
    let blend = chat.interruptBlend()          // 0.4초
    try meEngine.playBlended(performance: plans.me, blend: blend)
    try otherEngine.playBlended(performance: plans.other, blend: blend)
}                                              // 거짓: 이미 둘 다 기다리는 중이라 할 일이 없다
```

- 섞는 시간은 `chat.interruptBlend()`가 주는 값을 쓴다. 0.2~0.8초를 비교해 정한 값(0.4초)이고 묶음에 들어 있다. 숫자를 앱에 적어 두지 않는다.
- 중단한 뒤에는 `lines()`가 비고 `said(now:)`가 `nil`이다. 끊긴 메시지와 연기하지 않은 메시지는 말풍선에서 다 말한 것으로 처리한다.
- 그 뒤의 `say`는 평소와 같다.
- `interrupt`가 참을 돌려준 뒤 `plans`가 실패하면 엔진은 끊기기 전의 계획을 그대로 재생하고 있다. `plans`부터 다시 한다.

### 3.9 화면의 이벤트에 맞춰 연기시키기 (연기 지시)

메시지 없이 아바타에게 시키는 연기다. 상대가 입력 중일 때 상대 보기, 알림이 뜨면 위 보기처럼 감정이 아닌 화면의 일에 쓴다. 감정 표현은
메시지 판정이 맡으므로 지시는 시선과 고개를 앞세운다. 메시지 전송 실패나 응답 대기처럼 분명한 동작이 필요한 일에는 표정과 감정 모션을
쓰는 프리셋이 있다.

```swift
// 상대가 입력을 시작했다: 상대 아바타가 내 쪽을 본다 (입력이 끝날 때까지)
_ = try chat.directPreset(who: .other, id: "event_typing", at: now)
try replan()
// 상대가 보내지 않고 입력을 멈췄다
if try chat.release(who: .other, at: now) { try replan() }
// 메시지가 오면 유지하던 지시는 저절로 풀린다 (release를 부르지 않아도 된다)
```

| 프리셋 id (`chat.presets(group: "event")`) | 하는 것 |
|---|---|
| `event_typing` | 상대 아바타 쪽을 본다. 다음 메시지나 `release`까지 유지 |
| `event_notice_up` | 위를 본다(알림) |
| `event_look_input` | 아래를 본다(입력창) |
| `event_other_came` | 상대 쪽을 보고 끄덕인다(상대가 들어옴) |
| `event_called` | 끄덕인다(부름에 대답) |
| `event_no` | 고개를 젓는다 |
| `event_bow` | 꾸벅 인사한다 |
| `event_send_failed` | 머쓱한 얼굴로 머쓱 모션을 하고 땀 기호가 뜬다(메시지 전송 실패) |
| `event_waiting_reply` | 상대 쪽을 보며 궁금한 얼굴로 궁금함 모션을 한다(응답 대기 중). 한 번 하고 대기로 돌아간다 |

- **모션 탭의 표현을 단독으로**: `chat.presets(group: "motion")`의 30개는 모션 탭의 표현 하나를 그 감정 얼굴과 함께 연기한다.
  id는 `motion_<모션 이름>`이다: `motion_smile`(웃음), `motion_shy`(부끄러움), `motion_sorry`(미안), `motion_cry`(슬픔),
  `motion_celebrate`(축하), `motion_wave`(손흔들기), `motion_nod`(끄덕), `motion_shake`(도리도리) 등. 이벤트처럼
  `directPreset(who:id:at:)`으로 부른다.
- 프리셋 대신 직접 적을 수도 있다: `chat.direct(who:directionJson:at:)`에
  `{"gaze": {"to": ["up", "other"], "each": 1.0}, "head": ["nod"], "hold": 2}` 같은 JSON을 준다. 볼 곳은 아홉 방향 이름(`front`, `up`,
  `down`, `left`, `right`, `up_left` …), `"other"`(상대 아바타 쪽), `[가로, 세로]`(−1~1)이고, 고개 동작은 `nod`, `shake`, `bow`, `tilt`,
  `tilt_left`, `tilt_right`다. 형식이 틀리면 `Refused`이고 대화는 그대로다.
- 지시는 받은 뒤 0.3초에 시작한다. 그 아바타가 하던 대기 동작은 끊는다. 앞 메시지를 연기하는 중이면 그 뒤에 한다.
- 지시도 번호를 받고 `lines()`에 글이 빈 줄로 나온다. 말풍선에는 보이지 않게 한다.
- `release`가 거짓이면 그 아바타가 유지하는 지시가 없다(이미 풀렸거나 메시지가 와서 풀렸다). 계획을 다시 받을 필요가 없다.
- 이벤트가 생기는 자리(상대가 입력을 시작함·멈춤, 상대가 들어옴, 알림이 뜸)를 한곳에서 받아 이 함수들을 부르게 모아 둔다.

### 3.10 아바타가 어느 쪽을 보게 하기 (시선 다이얼)

터치한 곳을 보게 하는 것처럼 지시의 아홉 방향으로 모자라면 시선 다이얼을 쓴다. 재생 중인 계획의 값에 더해진다.

```swift
meEngine.setLook(x: -0.35, y: 0, head: 1)      // 화면에서 상대가 왼쪽에 있을 때
// 매 프레임, seek 뒤 그리기 전에
meEngine.tick(dt: Float(dt))                   // 이것을 불러야 넣은 값으로 부드럽게 따라간다
// 끝나면
meEngine.setLook(x: 0, y: 0, head: 0)
```

- `x`: 왼쪽 −1 ~ 오른쪽 +1, `y`: 위 −1 ~ 아래 +1 (화면 기준). `head`: 머리가 시선을 따라가는 정도 0~1.
- 이 방법은 시선과 고개 방향만 옮긴다. 끄덕임·갸웃 같은 동작은 연기 지시(3.9)로 시킨다.
- 재생 중에는 `setArm`·`setLeg`가 무시된다(몸짓과 겹치면 팔이 튄다).

### 3.11 백그라운드와 채팅방 나가기

- 백그라운드에 있던 시간은 시계에 넣지 않는다. 프레임마다 더하는 시간을 0.1초로 자르면 돌아왔을 때 멈췄던 자리에서 이어진다.
- 도착 시각(`at`)을 앱 시계보다 앞선 값으로 주면 되돌릴 수 없다. 대화의 기준이 그 시각으로 옮겨 가서 그 뒤 메시지가 줄을 서다 거절된다.
  잘못 줬으면 새 `Chat`을 만든다.
- 채팅방을 나가면 `Chat`과 마지막 계획을 놓는다. Swift는 참조를 놓으면 되고, Kotlin은 `chat.close()`, `performance.close()`,
  `engine.close()`를 부른다.
- 같은 채팅방에 다시 들어오면 새 `Chat`으로 시작한다. 엔진은 지난 대화를 저장하지 않는다.
- GPU로 그리면 앱이 포그라운드가 아닐 때 `surface.draw`를 부르지 않는다. 레이어는 마지막 그림을 보이고 있다. 돌아오면 그대로 다시 부른다.

### 3.12 오류 처리

오류는 세 종류다(Swift `MobileError.Refused` / `.Engine` / `.Gpu`, Kotlin `MobileException.Refused` / `.Engine` / `.Gpu`). 어느 쪽이든 대화와
엔진은 부르기 전 그대로이고, 오류 메시지에 사용자가 쓴 글은 들어가지 않는다.

| 종류 | 뜻 | 앱이 할 일 |
|---|---|---|
| `Refused` | 앱이 준 값을 받지 않았다: 글이 2,000자를 넘음, 시각이 이상함, 읽을 수 없는 대괄호 태그, 너무 밀린 메시지, `labelsJson`이 읽히지 않음, 섞는 시간이 0~10초 밖 | 글을 입력창에 남기고 계속한다. 메시지 전송 자체를 막을지는 앱이 정한다 |
| `Engine` | 그 밖의 모든 오류: 깨졌거나 버전이 다른 묶음, 묶음에 없는 이름이 든 계획 | 앱이나 패키지의 문제다. 엔진과 묶음이 같은 패키지의 것인지부터 본다 |
| `Gpu` | GPU가 없거나(`GpuContext()`), 레이어를 쓸 수 없거나(`GpuSurface`), GPU·레이어가 실패했다(`draw`, `resize`) | CPU(`renderInto`)로 그린다. 한 번 실패한 GPU는 다시 쓰지 않는다 |

`say`는 됐는데 그 뒤 `plans`나 `playBlended`가 실패하면 메시지는 대화에 들어가 있다. 목록에는 보이고, 다음에 성공하는 계획부터 연기된다.

### 3.13 메시지를 연기 모델로 판정하기 (iOS)

기본은 엔진의 단어 규칙이 메시지의 감정을 고른다(`labelsJson: nil`). 연기 모델을 쓰면 문장별 표정·의도·세기·몸짓을 모델이 판정하고,
유해 표현도 걸러 낸다. 모델 실행기는 iOS에만 있다. Android에서 모델을 쓰려면 실행기를 따로 만들어야 하고, 엔진의 세 함수(`judgeRequest`,
`judgeAloneRequest`, `judgeRead`)는 Kotlin에도 있다.

모델은 베이스에 연기 어댑터를 얹어서 읽는다. 같은 베이스를 번역 같은 다른 일에 쓸 때는 어댑터를 끄고(`adapterScales: [0]`) 돌린다.
요청과 읽기에는 모델의 형식을 준다.

같은 베이스에 어댑터를 여럿 쓰는 방법은 둘이다(반응 이모지 어댑터 `reaction-gemma-emoji-v5-f16.gguf` 등).

- **같이 올리기:** `ActingModel(path:adapters:gpu:)`에 모두 넘기고, 요청마다 `adapterScales`를 준다. 어댑터 순서대로, 연기 판정이면
  `[1, 0]`, 번역이면 `[0, 0]`이다. 어댑터가 둘 이상일 때 `adapterScales`를 빼면(`nil`) 모두 1로 켜져 판정이 틀린다.
  `prepare`에도 판정과 같은 세기를 준다. 세기 0인 어댑터는 계산에서 빠지므로 요청 시간은 같고, 어댑터 하나만큼(약 48 MB) 메모리를 더 쓴다.
- **교체:** 하나만 올리고, 다른 어댑터가 필요할 때 `model.replaceAdapters([반응URL], .readAll)`로 바꿔 끼운다. 베이스는 다시 읽지 않는다.
  블로킹이니 생성처럼 다른 스레드에서 부르고, 생성 중이면 그 생성이 끝난 뒤에 바뀐다. 미리 읽어 둔 앞부분은 버려지므로, 바꾼 뒤 처음
  판정은 앞부분부터 다시 읽는다. 파일이 없거나 못 읽으면 `adapterNotFound`·`adapterUnreadable`을 던지고 베이스만 남는다
  (`await model.adapterCount`가 0). 이때 번역은 그대로 돌고, 판정은 어댑터를 다시 올리기 전까지 단어 규칙으로 한다. 두 번째 인자를 빼면
  (`.keepShared`) 새 목록에도 있는 어댑터는 다시 읽지 않고 그대로 둔다. 필요할 때 하나씩 더해 가며 유지하려면
  `[연기URL, 반응URL]`처럼 지금 목록에 더한 목록을 넘긴다(`.keepShared`). 이 모델은 `.v6`이다(예전 모델 `qwen-acting-v5`는 `.v4`).

```swift
import ActingModel

// 한 번 읽어 계속 쓴다. 시뮬레이터는 gpu: false
// baseURL: gemma4-e2b-Q6_K-p4-v82k.gguf, adapterURL: acting-gemma-c3e2-f16.gguf
let model = try await Task.detached { try ActingModel(path: baseURL, adapters: [adapterURL], gpu: true) }.value

// 메시지 하나. earlier: 앞 메시지들(가려진 것도 넣는다), arrived: 도착했을 때의 앱 시계
func act(text: String, mine: Bool, earlier: [(mine: Bool, text: String)], arrived: Double) async throws {
    // SaidBefore.mine은 「지금 판정할 메시지를 보낸 쪽이 한 말인가」다. 「내가 한 말인가」가 아니다
    let context = earlier.suffix(3).map { SaidBefore(mine: $0.mine == mine, text: $0.text) }
    var labelsJson: String? = nil
    if let request = try judgeRequest(bundle: bundle, format: .v6, text: text, context: context) {
        // (오류 처리는 줄였다. 던져진 오류마다 할 일은 아래 표에 있다)
        let generated = try await model.generate(system: request.system, user: request.user,
                                                 grammar: request.grammar, maxTokens: Int(request.runTokens))
        guard generated.finished else { return }            // 잘린 답: 연기하지 않는다
        let tokens = generated.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
        // 한 번만 묻는다(혼자 다시 묻지 않는다: 아래 「혼자 다시 묻기」)
        let judged = try judgeRead(bundle: bundle, format: .v6, text: text, answer: generated.text, tokens: tokens, alone: nil)
        if judged.blocked { return }                        // 유해 표현: 연기하지 않는다
        labelsJson = judged.labelsJson
    }
    let at = max(arrived, now - (chat.startMargin() - 0.1)) // now: 판정이 끝난 뒤의 앱 시계
    _ = try chat.say(who: mine ? .me : .other, text: text, at: at, labelsJson: labelsJson)
    try replan()
}
```

| 결과 | 앱이 할 일 |
|---|---|
| `judgeRequest`가 `nil` (이모지만 있는 글 등) | 단어 규칙으로 연기한다(`labelsJson: nil`) |
| `judged.labelsJson`이 있음 | 그대로 `say`에 준다 |
| `judged.blocked` | 연기하지 않는다. 목록에는 가려진 메시지로 보인다. 다음 메시지의 앞 대화에는 넣는다 |
| `blocked`가 아니고 `labelsJson`이 `nil` | 단어 규칙으로 연기한다 |
| `generated.finished == false`, `ActingModelError.requestTooLong`·`.requestInvalid`, `judgeRead`가 던짐 | 연기하지 않는다. 답을 끝까지 살펴볼 수 없었기 때문이다 |
| 그 밖의 `ActingModelError` | 단어 규칙으로 연기한다 |
| `CancellationError` (앱이 화면을 떠남) | 돌아오면 같은 메시지를 처음부터 다시 판정한다 |

- 토큰 수는 `request.maxTokens`가 아니라 **`request.runTokens`** 를 준다. 작은 쪽을 주면 유해 표현 줄이 잘릴 수 있다.
- 판정은 메시지가 온 순서대로 하나씩 한다. 앞 메시지를 `say`한 뒤에 다음 메시지를 판정한다. 판정이 끝나기 전에 규칙으로 먼저 연기를
  시작하지 않는다(표정이 바뀌며 흔들리고, 가려질 메시지를 연기하게 된다).
- 백그라운드에서는 GPU를 쓸 수 없다. 화면을 떠나면 돌던 판정을 취소하고, 돌아오면 그 메시지부터 다시 한다.
- **모델이 없으면(파일 없음, 읽는 중, 읽기 실패) 단어 규칙으로 연기하고 아무것도 걸러 내지 않는다.** 이때 메시지를 가릴지는 제품에서 정할 일이다.
- **혼자 다시 묻기는 하지 않는다**(2026-10-21 결정). 앞 대화 때문에 확신하지 못한 문장이 있어도 메시지만 다시 묻지 않고 첫 답을 쓴다.
  실제 대화 평가에서 그런 문장 259개 가운데 다시 묻기가 표정을 바꾼 18개는 바꾸기 전에 맞던 것이 10, 바꾼 뒤 맞은 것이 7이었고,
  메시지 5개 중 1개를 두 번 판정해 늦췄다(아이폰 14 Pro에서 한 번에 0.6초 안팎). 스튜디오도 기본으로 묻지 않는다. 함수
  (`judgeAloneRequest`, `judgeRead`의 `alone`)는 남아 있다: 다정한 대화 뒤의 위협처럼 앞 대화에 끌린 판정을 바로잡으려는 쓰임이 생기면
  `judgeAloneRequest`가 주는 요청을 한 번 더 묻고 그 답을 `judgeRead`에 `alone`으로 준다(실패하거나 잘리면 `alone: nil`).
- **기다리는 동안 다음 메시지의 앞 대화를 미리 읽는다.** 다음 메시지가 판정될 때 그 메시지의 문장만 읽으면 된다. 판정을 기다리는
  메시지가 없을 때 부른다(판정 줄에 메시지가 남아 있으면 그 메시지의 앞 대화가 이미 정해져 있으니 부르지 않는다).

  ```swift
  // 다음에 말할 쪽을 짐작한다(대화는 오가니 마지막에 말한 쪽의 반대). 틀려도 손해는 없다: 지시문까지만 다시 쓴다
  let next = !lastMessage.mine
  let context = earlier.suffix(3).map { SaidBefore(mine: $0.mine == next, text: $0.text) }
  if let start = try judgeTalkStart(bundle: bundle, format: .v6, context: context) {
      try await model.prepare(system: start.system, userStart: start.userStart)
  }
  ```
  - 앞 대화가 없으면(대화의 첫 메시지) `nil`이다. 미리 읽을 것이 없다.
  - `prepare`는 모델을 쓰는 일이라 판정과 같은 줄에서 차례로 돈다. 판정 중 GPU를 쓰는 규칙(CPU로 그리기, 백그라운드 금지)도 같다.
  - 실패해도 다음 판정은 처음부터 읽을 뿐이다. 오류를 사용자에게 보일 필요가 없다.
- **`generate`는 단어의 나머지를 추측해 붙여 한 번에 계산한다**(`drafting`, 기본으로 켜짐). 표정·의도·몸짓 이름처럼 문법에 적힌 단어를
  쓰는 중이면 남은 글자와 쉼표를 미리 붙여 계산하고, 모델이 그 자리에서 고를 토큰과 같은 데까지만 받아들인다. 고르는 토큰은 한 토큰씩
  할 때와 같다. 확률은 한 번에 계산한 값이라 아주 조금 다르다(맥에서 스튜디오와의 차이가 그전과 같은 최대 3.1e-3). 끄려면
  `generate(…, drafting: false)`.
- 맥 GPU에서 잰 효과(녹화된 60개 메시지, 방식마다 두 바퀴): 메시지당 0.266초 → 미리 읽기 0.243초, 추측 0.234초, 둘 다 0.212초(−20%).
  미리 읽기는 메시지가 오기 전에 0.064초가 든다. 아이폰 값은 「측정」에 `-measure-compare`를 주고 잰다.
- 판정 시간은 아이폰 14 Pro(GPU, 식힌 상태, 충전기 뺌, Release 빌드)에서 메시지당 평균 0.86초, 중간값 0.83초, p90 1.12초였다
  (프롬프트 처리 0.31초, 답 생성 0.55초). 맥 GPU에서는 0.25~0.34초. 1초를 넘으면 넘는 만큼 말이 늦게 시작한다.
- **기기에서 잴 때는 Release 빌드로 잰다.** Xcode의 실행 기본값인 Debug는 실행기의 Swift 코드가 최적화되지 않아 약 15% 느리다(같은
  기기에서 Debug 1.01~1.23초).
- 쉬지 않고 60개를 판정하면 Release에서 발열이 fair까지 오른다(Debug에서는 serious, 끝 무렵 2초 안팎).
- 모델 파일이 2 GB이지만 아이폰 14 Pro에서 문제없이 읽혔다(앱의 메모리 최대 256 MB. 모델 파일이 차지하는 메모리는 이 값에 다 잡히지
  않을 수 있다). 다른 기기에 넣기 전에는 iOS 예제의 「측정」 버튼이 스튜디오가 답한 메시지 60개를 기기에서
  판정해 시간·메모리·발열·배터리와 답이 같은지를 `Documents/measure-<시각>.json`에 남긴다(파일 앱에서 꺼낸다). 앱에 넣기 전에 대상
  기기에서 한 번 돌려 본다.

### 3.14 메시지의 연기 다시 보기

말한 메시지의 연기를 나중에 똑같이 다시 보여 준다. 판정·계획을 다시 하지 않고, 그때 재생한 계획에서 그 메시지 구간만 잘라 앱이
디스크에 둔다. 다시 만드는 것과 달리 처음과 같은 연기가 나온다(앞 대화·분위기·난수가 그대로다).

**잘라 두기**: 메시지의 대사가 끝나고 여유 시간이 지나면, 지금 재생하는 두 계획에서 그 구간을 잘라 JSON으로 저장한다.

```swift
// line: chat.lines()에서 그 메시지(say가 돌려준 번호)의 줄. 시각은 앱 시계
let (from, to) = (line.start - 1.0, line.end + 1.5)       // 표정은 말보다 먼저 들어오고 말 뒤에 물러난다
guard to <= now else { return }                           // 아직 연기 중이면 기다린다
let me = try mePlan.cut(bundle: bundle, from: from, to: to).toJson()
let other = try otherPlan.cut(bundle: bundle, from: from, to: to).toJson()
// me, other, 길이(to - from)를 메시지의 키로 디스크에 둔다
```

**다시 보기**: 읽은 조각을 지금 시각에 놓고 섞어 들어간다. 끝나면 대화의 계획으로 섞어 돌아온다. 시계는 대화의 시계를 그대로 쓴다.

```swift
let mine = try Performance(json: meData).startingAt(seconds: now)
let others = try Performance(json: otherData).startingAt(seconds: now)
try meEngine.playBlended(performance: mine, blend: 0.2)
try otherEngine.playBlended(performance: others, blend: 0.2)
// 매 프레임 seek(now). now >= 시작 + 길이가 되면 대화의 지금 계획을 playBlended(…, 0.2)로 다시 준다
```

- **같은 그림**: 잘라 둔 조각은 그 구간에서 원래 계획과 같은 값을 낸다(엔진 시험: 같은 시각에 놓으면 비트까지, 다른 시각에 놓으면
  부동소수 오차 1e-3 안). 계획을 갈아탈 때 0.2초 섞던 부분은 계획에 없으니 다시 보기에는 나오지 않는다.
- **글이 없다**: 조각의 대사는 시각(`start`·`end`, 글자별 시각)만 있고 글은 빈 문자열이다. 디스크의 파일에 대화 내용이 남지 않는다.
  다시 보기의 말풍선은 앱이 가진 그 메시지의 글로 보여 준다.
- **크기**: 아바타 하나의 조각이 평균 약 8 KB다(샘플 대화 8개의 조각 60개, 앞 1초·뒤 1.5초). 나·상대 한 쌍은 약 16 KB.
- **언제 자르나**: 대사가 끝난 뒤 곧바로 자른다. 대화의 계획은 새 메시지가 온 시각 이전을 바꾸지 않으므로, 지금 재생하는 계획이 그 메시지를
  보여 준 그대로를 갖고 있다. 긴 대화가 접히면(쉬는 중 600초) 앞 메시지는 `lines()`와 계획에서 빠지니 그 전에 자른다.
- **어떤 계획에서**: 그 메시지를 보여 준 두 엔진의 계획(마지막으로 `playBlended`한 `ChatPlans`)에서 자른다. 조각은 조합(옷)에 매이지 않는다.
  옷을 바꾼 뒤에도 같은 연기를 새 옷으로 다시 보여 준다.
- **묶음이 바뀌면** 예전 조각은 버린다. 조각은 같은 묶음의 엔진만 읽는다(3.1의 「엔진과 묶음은 같은 패키지의 것」). 예제는 `shared.json`의
  해시로 폴더를 나누고 다른 폴더를 지운다.
- **디스크와 용량**: 저장은 앱이 맡는다. 예제(`engine/apple/Example/Sources/ReplayStore.swift`)는 `Library/Caches/replays/<묶음 해시>/`에
  메시지 하나에 파일 하나를 두고, 20 MB를 넘으면 가장 오래 쓰지 않은 것부터 지운다. Caches는 공간이 모자라면 시스템이 비울 수 있으니,
  읽지 못하면 다시 보기 버튼을 거둔다.
- **다시 보는 중에 메시지가 오면** 예제는 다시 보기를 끝내고 새 계획으로 섞어 넘어간다. 30초마다 받는 계획(새로 말한 것이 없음)은 다시 보기를
  끊지 않고, 끝난 뒤 돌아갈 계획으로만 둔다.
- 앞뒤 여유(1초, 1.5초)는 보고 정할 값이다.
- Kotlin도 같다: `performance.cut(bundle, from, to)`, `startingAt(seconds)`, `toJson()`. 웹은 `cut(bundle, from, to)`, `startingAt(seconds)`, `toJson()`.
- 잘못된 구간(`to`가 `from`보다 앞, 숫자가 아닌 시각, 1시간을 넘는 구간)과 숫자가 아닌 시작 시각은 `Refused`다.

## 4. 꼭 지킬 것

- [ ] 엔진과 묶음은 같은 패키지의 것을 쓴다.
- [ ] 시계는 채팅방마다 하나, 앞으로만 흐른다. `say`의 `at`, `plans`, `seek`, `said`, `interrupt`에 같은 시계를 준다.
- [ ] 메시지가 없어도 30초마다 계획을 다시 받는다.
- [ ] 새 계획은 `seek(now)` 뒤 `playBlended`로 준다(처음 한 번만 `play`).
- [ ] 버퍼는 한 번 잡아 `renderInto`로 그린다. 매 프레임 `render`를 부르지 않는다.
- [ ] iOS에서 GPU로 그리면 CPU 그리기를 지우지 않는다. `MobileError.Gpu`가 나면 그 자리에서 `renderInto`로 넘어간다.
- [ ] GPU로 그리면 포그라운드가 아닐 때 `surface.draw`를 부르지 않는다. 떠날 때 그리던 프레임이 끝나기를 기다린다.
- [ ] `surface.draw`는 메인 스레드 밖에서 부른다.
- [ ] 연기 모델이 판정하는 동안은 GPU 화면이어도 CPU로 그린다.
- [ ] 다이얼(`setLook`·`setFeeling`·`setChannel`)을 쓰면 매 프레임 `tick(dt:)`을 부른다. 계획 없이 그리는 아바타도 `tick(dt:)`을 불러야 아이템의 보조 모션(날개, 꼬리 등)이 움직인다.
- [ ] Kotlin: `ChatPlans`는 `destroy()`, `Chat`·`Performance`·`AvatarEngine`은 `close()`.
- [ ] `say`·`plans`는 메인 스레드 밖의 계획 스레드 하나에서 차례로 부르고, 계획은 메인 스레드에서 엔진에 준다.
- [ ] 사용자가 친 대괄호 `[...]`를 어떻게 할지 정한다. 엔진은 대괄호를 연출 태그로 읽어서 글에서 빼고(`"[공지] 내일 모임"` → `"내일 모임"`),
      읽을 수 없는 태그(`"[ ] 우유 사기"`)는 `Refused`로 거절한다. 앱이 지우거나 바꿔서 넘기거나, 거절 메시지를 보여 준다.
- [ ] 섞는 시간은 계획 교체 0.2초, 연기 중단은 `chat.interruptBlend()`.
- [ ] 「끝까지 유지」 지시(`event_typing`)를 줬으면, 메시지 없이 끝날 때 `release`를 부른다.

## 5. 한도

| 무엇 | 한도 | 넘으면 |
|---|---|---|
| 메시지 글 | 2,000자(코드 포인트) | `say`가 `Refused` |
| 밀린 메시지 | 이미 계획한 줄이 새 메시지의 도착 시각보다 300초 넘게 뒤에 끝남 | `say`가 `Refused`. 저절로 건너뛰지 않는다. `interrupt`로 정리할 수 있다 |
| 말 빠르기 | 1~40 음절/초 (0은 거절) | `Chat`을 만들 때 `Refused` |
| 섞는 시간 | 0~10초 | `playBlended`가 `Refused` |
| `labelsJson` | 100,000바이트 | `say`가 `Refused` |
| 그림 크기 | 4096×4096 | 그리지 않는다(`renderInto`가 `false`) |
| 모델 판정의 앞 대화 | 마지막 3개만 쓴다 | 더 줘도 된다 |
| 한 메시지에서 모델이 판정하는 문장 | 8개 | 그 뒤 문장은 모델에게 묻지 않는다 |

## 6. 아직 엔진에 없는 것

스튜디오에서는 되지만 앱의 엔진에는 아직 옮기지 않은 것이다. 앱 코드로 흉내 내지 말고 엔진에 들어온 뒤에 쓴다.

| 무엇 | 스튜디오에서 | 앱에서 지금 |
|---|---|---|
| Android의 모델 판정 | | 모델 실행기가 없다. 단어 규칙으로 연기한다 |
| Android의 GPU 그리기 | | CPU(`renderInto`)로 그린다. Vulkan 1.1 이상 기기에서 GPU로 그리는 것이 다음 단계다 |
| 글자가 들어오는 대로 연기, 목소리에 입 맞추기 | | 없다 |
| 헤어 끝 휘기(따라 출렁 · 바람 살랑) | 모든 헤어의 끝이 고개를 따라 출렁인다(`pipeline/hair_motion.py`, 「헤어」 탭) | 없다. 헤어는 머리에 붙어 그대로 움직인다 |


## 7. 바뀐 것과 앱이 할 일

최신이 위다. 받은 패키지에 무엇이 들어 있는지는 `package.json`의 커밋(`commit`)과 만든 시각(`at`)으로 안다.

| 날짜 · 커밋 | 바뀐 것 | 앱이 할 일 |
|---|---|---|
| 2026-12-27 · `a065f63` · `669b41e` · `88a1884` | **v2 옷의 모션 8개에서 팔과 발이 자연스럽게 움직인다.** 무서움 · 시무룩 · 춤 이어 추기 · 점프 스쿼트는 팔이 갑자기 접히지 않고, 생각하기 · 의심은 손이 볼 옆이 아니라 턱 아래로 온다. 궁금함은 뒷짐의 팔꿈치를 조금 더 접고, 흔들흔들은 발이 바닥에 붙어 있다. 모션의 이름과 길이는 그대로다. 묶음의 `v2/kit.json`이 바뀌었다 | 묶음을 새로 받는다. 코드는 그대로다 |
| 2026-12-26 · `ddf0649` · `b32cdc7` | **인상 2가 깜빡일 때 눈을 끝까지 감는다.** 궁금함 · 생각 중 · 의심 · 깨달음 · 고민 중 모션에서 눈이 반만 감기던 것을 고쳤다. **비치는 소매(`setup056`)의 팔꿈치에 살색 선이 보이지 않는다**(손을 몸 앞으로 올릴 때). 묶음의 그 모션과 아이템 데이터가 바뀌었다 | 묶음을 새로 받는다. 코드는 그대로다 |
| 2026-12-26 · `3461f81` | **v2 코트(`setup044`)는 다리를 조금만 벌린다.** 허벅지와 종아리가 기본 자세에서 10°까지만 돌아 옆선과 밑단이 깔끔하다. 앉거나 발을 차는 모션이 이 옷에서만 작아진다. 묶음의 그 아이템 하의에 `rules`가 생겼다 | 엔진과 묶음을 함께 바꾼다. 코드는 그대로다 |
| 2026-12-26 · `fe9a41e` | **v2 도복(`setup005` · `setup006`)과 코트(`setup044`)의 옆선이 곧게 내려온다.** 상의 밑단 위로 나온 엉덩이를 바지 허리까지 가려, 옆선에 계단이 생기지 않는다 | 엔진을 바꾼다. 묶음과 코드는 그대로다 |
| 2026-12-25 · `d52ae64` | **v2 옷에서 화살(`item046`)이 끊겨 보이지 않는다.** 화살대의 빈 곳을 왼손이 가리도록 왼손에 맞춰 놓는다. `v2/kit.json`에 `gripLeft`가 생겼다 | 엔진과 묶음을 함께 바꾼다. 코드는 그대로다 |
| 2026-12-25 · `74d3e67` | **앱에서 파츠 v2 옷을 입힐 수 있다.** 엔진이 옷을 직접 휘어 그린다(`V2Kit`, `WornBody`, `wear`, `takeOff`). 정해진 모션을 재생하는 `playMotion` · `motionNames` · `motionDuration`도 앱에 생겼다. 묶음에 `v2/`(공용 파일 하나와 아이템 파일)가 생겼다 | v2 옷을 쓰려면 3.3절대로 입힌다. 쓰지 않으면 할 일이 없다. 아이폰에서의 속도는 아직 재지 않았으니 두 아바타의 프레임 시간을 확인한다 |
| 2026-12-24 · `921377d` | **양팔로 드는 상자(`item016`)가 흔들리지 않는다.** 대기 모션에서 상자의 글자가 꼬리처럼 휘던 것을 한 조각으로 고정했다. 묶음의 그 아이템 뼈와 가중치가 바뀌었다 | 묶음을 새로 받는다. 코드는 바꿀 것이 없다 |
| 2026-11-09 · `8511e26` | **쓴웃음의 한쪽 웃음이 웃음이 나오는 순간에만 짓는다.** 걱정·피곤함·슬픔 같은 얼굴에 웃음(`ㅎㅎ`·`ㅋㅋ`·`하하`)이 붙으면 입이 한쪽으로 웃던 것이 문장 내내 이어져, 위로하는 말("푹 자렴 ㅎㅎ")이 말하는 동안 삐뚤어져 보였다. 이제 웃음 글자가 나오는 순간부터 웃음이 이어지는 동안(최소 0.6초)만 한쪽으로 웃고 놓는다. 묶음의 연기 규칙에 `BITTER_HOLD`가 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-11-09 · `1e39007` | **짧게 스치는 두려움이 파란 그림자를 번쩍이지 않는다.** 놀람·부끄러움을 유지하는 중에 두려움이 잠깐 스치면(`으악!`) 이마·눈 근처의 파란 그림자(무서움 그림자)가 3프레임 만에 40%까지 올랐다가 0.4초 안에 꺼지던 것이 없어졌다. 그림자는 두려움을 실제로 유지할 때만 나온다(피부색과 같은 규칙). 묶음의 얼굴 데이터에 `skinParts`가 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-11-04 · `5e774be` | **`ActingModel`이 모델을 연 채로 어댑터를 바꿔 끼운다.** `replaceAdapters(_:_:)`가 베이스와 컨텍스트는 두고 올린 어댑터 목록을 새 목록으로 바꾼다. 빈 목록도 된다. 빠지는 어댑터는 메모리에서 풀고, 미리 읽어 둔 앞부분은 버린다. 두 번째 인자: `.keepShared`(기본)는 새 목록에도 있는 어댑터를 다시 읽지 않고 두고, `.readAll`은 모두 다시 읽는다. 실패하면 `adapterNotFound`·`adapterUnreadable`을 던지고 베이스만 남는다. `adapterCount`가 `nonisolated let`에서 actor 안의 값으로 바뀌었다. 엔진·묶음·다른 API는 그대로다. 맥 GPU에서 한 번 바꾸는 데 약 0.02초 걸렸다(아이폰은 재지 않음) | `ActingModel`만 바꾼다. `model.adapterCount`를 읽는 코드가 있으면 `await`를 붙인다. 어댑터를 둘 이상 올리면 판정·`prepare`에 반드시 세기를 준다(`nil`이면 모두 켜진다). 교체 방식은 3.13의 「교체」대로 `replaceAdapters([반응URL], .readAll)`를 부르고, 판정 상한 시간에 교체 시간도 넣는다 |
| 2026-11-03 · `972726a` | **모델 파일을 받는 곳이 바뀌었다.** 이 저장소는 모델 파일을 더 갖지 않는다(Git LFS 를 쓰지 않는다). 앱과 스튜디오가 쓰는 모델은 tokki-models 의 `output/`(Git LFS)에 모여 있고, 패키지 도구·iOS 예제·Swift 테스트가 거기서 읽는다. 패키지의 `ios/models/` 두 파일, 엔진·묶음·`ActingModel`·API 는 그대로다 | 없다. 모델 파일을 따로 받는다면 tokki-models `output/` 에서 받는다(크기·sha256 은 그 폴더의 `manifest.json`) |
| 2026-11-03 · `42d31da` | **연기 모델의 베이스 파일이 바뀌었다.** `gemma4-e2b-Q6_K-p4-v66k.gguf`(1.99 GB) 대신 `gemma4-e2b-Q6_K-p4-v82k.gguf`(2.09 GB, 2,092,592,608바이트). 번역에 베트남어·중국어(간체)·스페인어를 쓰도록 단어 목록을 66,429개에서 81,861개로 늘린 것이다. 연기 어댑터(`acting-gemma-c3e2-f16.gguf`)와 판정은 그대로다(판정 평가에서 줄마다 같다). 엔진·묶음·`ActingModel`·API는 바뀌지 않았다. 베이스는 이제 저장소(Git LFS)에 없고 tokki-models에서 받는다. 「모델 파일 포함」으로 만든 패키지의 `ios/models/`에는 그대로 들어 있다 | 앱에 넣거나 내려받는 베이스 파일을 새 파일로 바꾸고, `baseURL`이 가리키는 파일 이름을 고친다. 예전 파일은 지운다(앱이 약 98 MB 커진다). 번역도 이 베이스에서 어댑터를 끄고 돈다. 아이폰에서의 판정 시간은 새 베이스로 아직 재지 않았다 |
| 2026-10-28 · `400ebe0` | **아이템의 보조 모션.** 날개 파닥임, 촛불 일렁임, 회전, 반짝임, 물총 방울, 꼬리 살랑임 등 아이템이 혼자 움직이는 것을 엔진이 그린다. 반복하는 것은 계획을 재생하는 동안 `seek`에 준 앱 시계로, 재생하지 않을 때는 `tick`에 준 시간으로 돈다. 동물 탈 귀, 라멘 김, 스카우터 숫자, 로켓 불꽃, TV 띠처럼 한 번만 하는 것은 그 아바타가 대사를 시작할 때마다 한 번 한다. 묶음의 `shared.json`에 `accessories`가 생겼다 | 엔진과 묶음을 함께 바꾼다. 하나만 바꿔도 돈다(이전 엔진은 `accessories`를 읽지 않고, 새 엔진은 그것이 없는 묶음에서 아이템을 움직이지 않는다). 코드는 그대로다. 계획 없이 다이얼로만 그리는 화면은 `tick`을 불러야 아이템이 움직인다 |
| 2026-10-21 · `17cc339` | **혼자 다시 묻기를 하지 않는다.** 앞 대화 때문에 확신하지 못한 문장이 있어도 첫 답을 쓴다. 실제 대화에서 판정이 나아지지 않고 메시지 5개 중 1개를 두 번 판정했다. 스튜디오도 기본으로 묻지 않는다(`classify_message(alone=True)`일 때만). 엔진과 함수는 그대로다 | `judgeAloneRequest`를 부르던 코드를 빼고 `judgeRead`에 `alone: nil`을 준다(3.13). 그대로 두어도 돌지만 스튜디오와 판정이 달라질 수 있다 |
| 2026-10-21 · `d0bec75` | **판정을 빠르게.** 엔진에 `judgeTalkStart`(다음 메시지 요청의 앞부분: 지시문과 앞 대화)가, `ActingModel`에 `prepare(system:userStart:)`(앞 대화를 미리 읽어 둠)와 `generate`의 `drafting`(단어의 나머지를 추측해 한 번에 계산, 기본 켜짐)이 생겼다. `Generated`에 `steps`·`draftsTaken`·`promptKept`가 생겼다. 어댑터 세기가 그대로면 다시 설정하지 않는다 | 엔진과 `ActingModel`을 바꾼다(묶음은 그대로). 기다리는 동안 `prepare`를 부르면 판정이 빨라진다(3.13). 부르지 않아도 추측 생성으로 조금 빨라지고, 기존 코드는 그대로 돈다 |
| 2026-10-21 · `e65a09f` | **잠깐 지나가는 표정은 피부색을 바꾸지 않는다.** 화남의 붉어짐과 시무룩의 옅은 붉은 기는 유지하는 표정만 따른다. 짧은 화남(스침·속마음)이 얼굴을 0.3초 만에 붉혔다 돌리던 번쩍임이 없어졌고, 강조 단어가 화난 얼굴에 더하던 붉어짐도 빠졌다. 묶음의 얼굴 데이터에 `skinColors`·`skinChannels`가 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-21 · `9fec0cd` | **메시지 연기 다시 보기.** `Performance`에 `cut(bundle:from:to:)`(앱 시계의 구간만 잘라 낸 조각, 글 없음), `startingAt(seconds:)`(조각을 그 시각부터 재생), `toJson()`(모바일에도)이 생겼다 | 엔진을 바꾼다(묶음은 그대로). 다시 보기가 필요하면 3.14대로 잘라 두고 재생한다. 부르지 않아도 기존 코드는 그대로 돈다 |
| 2026-10-20 · `c0f61b7`, `64c9ce2` | **연기 3차 모델(Gemma 4).** 모델 파일이 베이스 `gemma4-e2b-Q6_K-p4-v66k.gguf`(1.99 GB)와 연기 어댑터 `acting-gemma-c3e2-f16.gguf`(48 MB) 두 개가 됐다(예전 `qwen-acting-v5-Q4_K_M.gguf` 1.3 GB 대신). 아픔·역겨움 표정을 내고, 문장마다 몸짓을 고른다(사람이 어색하다고 평가한 몸짓은 엔진이 뺀다). `judgeRequest`·`judgeRead`가 형식(`JudgeFormat`)을 받고, `judgeAloneRequest`와 `judgeRead`의 `alone`(`JudgeAnswer`)이 생겼다: 앞 대화 때문에 확신하지 못한 문장을 메시지만 다시 물어 읽는다. `ActingModel`이 어댑터를 읽고(`init(path:adapters:gpu:)`) 요청마다 세기를 받는다(`generate(…, adapterScales:)`), 오류에 `adapterNotFound`·`adapterUnreadable`이 생겼다. 묶음의 연기 규칙에 `PROMPT_V6`·`CUE_ALLOW`·`CUE_SKIP_FACES`가 생겼다 | 엔진, 묶음, `ActingModel`, 모델 파일을 함께 바꾼다. 코드는 3.13대로 고친다: 모델을 베이스와 어댑터로 읽고, 세 함수에 `format: .v6`, 혼자 다시 묻기를 넣는다(넣지 않고 `alone: nil`로만 읽어도 돈다. 앞 대화에 끌린 판정이 그대로 남을 뿐이다). `ActingModelError`를 빠짐없이 `switch`하는 코드는 새 두 경우를 더해야 컴파일된다 |
| 2026-10-17 · `440daaa`, `32124a9`, `d1645cc` | **감정 모션을 통째로, 얼굴까지.** 짧은 문장(8음절 이하)이 확신 0.9 이상이면 대사 안 어느 문장이든 그 감정 모션을 통째로 한다(전에는 한 문장짜리 대사만, 확신 0.8). 어지러움·놀람·피곤함은 모션의 머리·눈·눈꺼풀·귀 움직임까지 하고, 다음 표정이 들어오면 물러난다. 계획의 몸짓에 `whole`·`until`, 묶음의 연기 데이터에 `wholeFaces`, 연기 규칙에 `WHOLE_EASE`·`WHOLE_FACE_MOTIONS`·`WHOLE_FACE_BONES`·`WHOLE_FACE_SKIP`·`FACE_MIN_P_FOR`가 생겼다. 모델의 확신이 0.6(화남·두려움 0.7)보다 낮은 표정은 약하게 연기한다(전에는 0.5). 어지러움 단어(어지러워·핑 돌아·멀미)를 단어 규칙이 알아듣는다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못하고, 이전 엔진은 새 계획의 모션 얼굴을 그리지 않는다). 코드는 그대로다 |
| 2026-10-16 · `f4d7052` | **이가 잠깐 가려졌다 보이지 않게.** 강한 기쁨 직전의 놀람 스침과 문장 끝의 입술 누름이 입 모양만 그리고, 이를 가릴지는 유지하는 표정이 정한다. 계획에 `<입 채널>@lips` 채널(예: `press_lips@lips`)이 나올 수 있다 | 엔진과 묶음을 함께 바꾼다(이전 엔진은 새 계획의 `@lips` 입 채널을 모르는 채널로 거절한다). 코드는 그대로다 |
| 2026-10-16 · `6d95dfb` | **시선·고개를 크게.** 연기자의 작은 시선(상대 보기, 말 사이 눈 돌림 등)은 1.5배, 작은 고개 동작(문장 끝 끄덕, 들을 때의 끄덕·기울임 등)은 2배로 커졌다(지시·대기 프리셋·큰 동작은 그대로). 머리가 시선을 리깅 탭만큼(좌우 60%, 위아래 80%) 따라가고, 위아래는 숙임으로 따라간다. 묶음의 연기 규칙에 `GAZE_GAIN`·`HEAD_GAIN`·`HEAD_MAX`·`CLOSE_FROM`, 연기 데이터에 `followSamples`·`followStep`이 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `95aa3e7` | **큰 시선·고개 동작.** 문장의 절반 정도가 리깅 탭만큼 큰 동작을 하나 한다: 평서문 끝에 크게 끄덕이거나 갸웃하고 머물고, 느낌표 끝에 고개를 젖히고, 문장 사이에 고개와 함께 멀리 옆을 보거나 위를 보며 생각하거나 아래를 봤다 올린다. 묶음의 연기 규칙에 `VARY_MOVE`·`VARY_MOVES`·`VARY_BIG_NOD`·`VARY_TILT_HOLD`·`VARY_CHIN_UP`·`VARY_LOOK_FAR`·`VARY_LOOK_HEAD`·`VARY_LOOK_UP`·`VARY_LOOK_DOWN`이 생겼고, 엔진이 `GAZE_FOLLOW_LAG`도 읽는다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `e537785` | **끄덕임이 숙임으로.** 연기의 끄덕임과 고개를 드는 동작이 머리 전체를 내리던 것(1px 안팎)에서 얼굴이 머리 윤곽 안에서 숙여지는 것으로 바뀌어 눈에 띈다. 대답·지시의 끄덕은 0.9초에서 1.1초가 되어, 지시로 고개를 움직이는 동작의 길이가 바뀐다. 묶음의 연기 규칙에 `NOD_GAIN`이 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `0208789` | **고개·시선 변주.** 같은 말을 다시 해도 문장 끝 고개가 다르다(끄덕 / 끄덕이며 한쪽으로 기울임 / 작게 두 번 끄덕, 느낌표는 고개 듦 / 들며 기울임). 강조 단어가 없는 문장은 가끔 가운데 단어를 짚고, 옆을 볼 때는 옆·옆 위·옆 아래 중 하나를 본다. 묶음의 연기 규칙에 `VARY_END`·`VARY_TILT`·`VARY_BEAT`·`VARY_BEAT_MIN`·`VARY_BEAT_NOD`·`VARY_BEAT_BROW`·`VARY_LOOKS`가 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `5764853` | **몸짓 크기 변주를 뺐다.** 감정에서 나온 몸짓이 다시 늘 같은 크기다(×0.85~1.15가 구분되지 않았다). 묶음의 연기 규칙에서 `VARY_SIZE`·`VARY_FIXED`가 빠졌다 | 엔진과 묶음을 함께 바꾼다(이전 엔진은 새 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `a4ab109` | **표정 늦춤을 뺐다.** 문장의 표정이 다시 늘 말보다 0.15초 먼저 들어온다(0~0.05초 늦추던 것이 눈에 띄지 않았다). 몸짓 크기 변주는 그대로다. 묶음의 연기 규칙에서 `VARY_LEAD`가 빠졌다 | 엔진과 묶음을 함께 바꾼다(이전 엔진은 새 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `21b81d0` | **연기 변주.** 같은 판정이라도 문장마다 표정이 0~0.05초 늦게 들어오고, 감정에서 나온 몸짓 크기가 ×0.85~1.15로 달라진다. 잠깐 스치는 감정은 입 모양만 보이고 이는 가리지 않는다. 묶음의 연기 규칙에 `VARY_LEAD`·`VARY_SIZE`·`VARY_FIXED`가 생겼다. 시작 여유(1.1초)는 그대로다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못한다). 코드는 그대로다 |
| 2026-10-16 · `e3323cc` | **말풍선 읽기가 계획을 기다리지 않는다.** `Chat`의 `lines()`, `said(now:)`, `startMargin()`, `interruptBlend()`가 다른 스레드에서 만드는 계획을 기다리지 않는다(전에는 계획 하나만큼 기다렸다. 시험에서 16.9 ms → 0.006 ms). `lines()`·`said`는 마지막으로 바뀐 때의 내용이다 | 엔진을 바꾼다(묶음은 그대로). `say`·`plans`를 계획 스레드로 옮긴다(3.5). 메인 스레드에서만 계획하던 코드도 그대로 돈다 |
| 2026-10-15 · `319995c` | **iOS에서 GPU로 그리기.** `GpuContext`, `GpuSurface`가 생겼다(Metal로 `CAMetalLayer`에 바로 그린다). 오류에 세 번째 종류 `MobileError.Gpu`(Kotlin `MobileException.Gpu`)가 생겼다. 엔진이 앱 실행 파일을 약 5.2 MB 키운다 | 엔진을 바꾼다(묶음은 그대로). `MobileError`를 빠짐없이 `switch`하는 코드는 `.Gpu`를 더해야 컴파일된다. GPU로 그리려면 3.2의 「GPU로 그리기」대로 한다(연기 모델이 판정하는 동안은 CPU로). 부르지 않으면 지금처럼 CPU로 그린다 |
| 2026-10-15 · `d999475` | **얇은 눈꺼풀.** 약한 표정에서 눈꺼풀이 눈 위에 머리카락처럼 얇게 걸리던 것을 조금 더 내려 보이게 했다(인상 1에서 가장 눈에 띔). 묶음의 얼굴 데이터에 `eyeTop`, `lidThin`이 생겼다 | 엔진과 묶음을 함께 바꾼다(새 엔진은 이전 묶음을 읽지 못하고, 이전 엔진은 새 묶음을 읽지만 눈꺼풀이 그대로다). 코드는 그대로다 |
| 2026-10-15 · `6861386` | **모션 프리셋 30개.** 모션 탭의 표현을 하나씩 단독으로 연기하는 `motion` 묶음(`motion_smile`, `motion_shy` …, `motion_nod`, `motion_shake`)이 생겼다 | 묶음을 새 것으로 바꾼다. 단독 연기가 필요한 자리에서 `directPreset(who:id:at:)`으로 부른다(3.9) |
| 2026-10-15 · `89a8dd2` | **이벤트 프리셋 2개: 전송 실패, 응답 대기 중.** 표정과 감정 모션 전체를 쓰는 이벤트 프리셋이 생겼다(`event_send_failed`: 머쓱 모션과 땀 기호, `event_waiting_reply`: 상대를 보며 궁금함 모션). 지시의 몸짓(`parts.gesture`)에 감정 모션 이름 28개를 쓸 수 있다 | 묶음을 새 것으로 바꾼다(프리셋이 묶음에 있다). 메시지 전송이 실패한 자리와 응답을 기다리기 시작한 자리에서 `directPreset`을 부른다(3.9) |
| 2026-10-15 · `e154b59` | **대기 동작, 연기 지시, 메시지 합치기.** 기다리는 아바타가 대기 동작 16가지를 스스로 골라 가끔 하고 더 자주 깜빡인다. 메시지가 오면 하던 동작을 끊고 시선을 돌린다. `Chat`에 `direct`, `directPreset`, `release`, `presets`가 생겼다(웹은 `presetsJson`). 「한꺼번에 표시」 대화에서 같은 쪽 메시지가 앞 메시지의 연기가 시작되기 전에 오면 둘을 한 번에 연기한다 | 엔진과 묶음을 함께 바꾼다(프리셋과 대기 값이 묶음에 있다). 대기는 할 일이 없다. 화면 이벤트 자리에서 `directPreset`·`release`를 부른다(3.9). 지시가 받는 번호의 줄은 글이 비어 있으니 말풍선에 보이지 않는다. 합쳐진 메시지는 같은 시간을 갖는다(3.5). 부르지 않아도 기존 코드는 그대로 돈다 |
| 2026-10-13 · `62dbf8b` | **버킷햇(`headwear001`)과 `backitem001`의 위치.** 원본 그림만 폭이 달라(208·207, 나머지는 200) 모자가 약 4% 크고 오른쪽으로 치우쳐 보였다. 이제 다른 아이템처럼 틀에 맞춰 줄이고 가운데에 놓는다. 커밋 `f0c66d9`로 만든 패키지(2026-10-13 18:12)에는 이 수정이 없다 | 묶음(`bundle/`)을 새 것으로 바꾼다. 코드는 그대로다 |
| 2026-10-13 · `c7f52f4` | **연기 중단.** `Chat.interrupt(now:)`, `Chat.interruptBlend()`가 생겼다. 커밋 `f0c66d9`로 만든 패키지부터 들어 있다 | 엔진과 묶음을 함께 바꾼다(섞는 시간이 묶음에 있다). 연기를 건너뛰거나 정리할 자리에서 부른다. 부르지 않아도 기존 코드는 그대로 돈다 |
| 2026-10-12 · `a2bf461` | **스튜디오 「패키지」 탭으로 만든 첫 패키지.** 실시간 대화(`Chat`, `say`, `plans`, `playBlended`), 두 종류의 오류(`Refused` / `Engine`), 앱 시계를 받는 `chat.said(now:)`, 모델 판정(`judgeRequest`, `judgeRead`, `JudgeRequest.runTokens`, Swift 패키지 `ActingModel`), 투명 배경(`setTransparent`)이 들어 있다 | 이 문서의 상황별 사용법대로 쓴다. 이보다 앞서 엔진을 직접 빌드해 넣은 앱은 세 가지를 확인한다: 모델에 주는 토큰 수가 `request.runTokens`인지, `judged.blocked`를 먼저 보는지, `said`에 앱 시계를 주는지 |

### 패키지를 새로 받았을 때

1. `package.json`의 커밋과 만든 시각을 보고, 위 표에서 지금 앱에 든 패키지보다 새로운 줄을 찾는다.
2. 엔진(`AvatarEngine/` 또는 `jniLibs/`와 `avatar_ffi.kt`)과 묶음(`bundle/`)을 **함께** 바꾼다. 모델을 쓰면 `ActingModel/`도 바꾼다.
3. 표의 「앱이 할 일」을 적용한다.
4. 조합 몇 개로 `engine.missing()`이 비어 있는지 본다. 비어 있지 않으면 앱의 아이템 목록과 묶음이 어긋난 것이다.
5. 채팅방에서 메시지 연기, 30초 넘게 기다리기, 연기 중단을 한 번씩 해 본다.
